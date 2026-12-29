"""The /v1/churn Blueprint. Register create_blueprint(service) in any Flask host."""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import shutil
import time
import uuid
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, g, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

from .contract import FILES, SCORE_SEMANTICS
from .errors import ChurnError
from .runs import RunService, busy_error

log = logging.getLogger("deciva_churn")
ORGANIZATION = re.compile(r"[A-Za-z0-9_-]{1,64}")
KEY = re.compile(r"[A-Za-z0-9._:-]{1,128}")


def create_blueprint(service: RunService) -> Blueprint:
    bp = Blueprint("deciva_churn", __name__, url_prefix="/v1/churn")
    keys = [k.encode() for k in service.settings.api_keys]

    @bp.before_request
    def authenticate():
        g.request_id, g.started = uuid.uuid4().hex, time.perf_counter()
        given = request.headers.get("X-API-Key", "").encode()
        if not any([hmac.compare_digest(given, k) for k in keys]):
            raise ChurnError("UNAUTHORIZED", "A valid X-API-Key header is required.", 401)
        g.organization_id = request.headers.get("X-Organization-Id", "")
        if not ORGANIZATION.fullmatch(g.organization_id):
            raise ChurnError("INVALID_ORGANIZATION", "X-Organization-Id must be 1 to 64 letters, digits, _ or -.", 400)

    @bp.after_request
    def finish(response):
        response.headers["X-Request-Id"] = g.request_id
        response.headers["Cache-Control"] = "no-store"
        log.info("request=%s %s %s status=%s ms=%.0f", g.request_id, request.method, request.path, response.status_code, (time.perf_counter() - g.started) * 1000)
        return response

    @bp.errorhandler(ChurnError)
    def known(e: ChurnError):
        response = jsonify(error={**e.as_dict(), "request_id": g.request_id})
        response.status_code = e.status
        if e.retry_after:
            response.headers["Retry-After"] = str(e.retry_after)
        return response

    @bp.errorhandler(HTTPException)
    def http(e: HTTPException):
        if e.code == 413:
            return known(ChurnError("REQUEST_TOO_LARGE", f"The request is larger than {service.settings.max_upload_mb} MB. Send gzip files.", 413))
        return known(ChurnError(e.name.upper().replace(" ", "_"), e.description or e.name, e.code or 500))

    @bp.errorhandler(Exception)
    def unknown(e: Exception):
        log.error("request=%s failed: %s", g.request_id, type(e).__name__)
        return known(ChurnError("INTERNAL_ERROR", "The request failed inside the service.", 500))

    @bp.post("/runs")
    def submit():
        if not service.ready:
            problem = service.model_problem
            raise ChurnError("MODEL_NOT_READY", problem.message if problem else "The worker is not running.", 503, {"reason": problem.code if problem else "WORKER_STOPPED"})
        key = request.headers.get("Idempotency-Key")
        if key is not None and not KEY.fullmatch(key):
            raise ChurnError("INVALID_IDEMPOTENCY_KEY", "Idempotency-Key must be 1 to 128 letters, digits or . _ : -", 400)
        if key is None and service.busy():  # before the upload is read; a keyed retry may still find its run
            raise busy_error()
        request.max_content_length = service.settings.max_upload_mb * 1024 ** 2
        as_of, history_start = _date("as_of_date"), _date("history_start")
        if as_of > datetime.now(timezone.utc).date() + timedelta(days=1):
            raise ChurnError("AS_OF_IN_FUTURE", "as_of_date is in the future.", 400)
        absent = [f for f in FILES if f not in request.files]
        if absent:
            raise ChurnError("MISSING_FILE", f"Missing file: {', '.join(absent)}.", 400, {"missing": absent})
        run_id, folder = service.new_folder()
        digest = hashlib.sha256(f"{as_of}|{history_start}|{service.model.version}|{service.model.threshold_version}".encode())
        try:
            for name in FILES:
                part = hashlib.sha256()
                with (folder / f"{name}.csv").open("wb") as out:
                    while chunk := request.files[name].stream.read(1 << 20):
                        part.update(chunk)
                        out.write(chunk)
                digest.update(part.digest())
        except BaseException:
            shutil.rmtree(folder.parent, ignore_errors=True)
            raise
        run, created = service.submit(run_id, g.organization_id, as_of, history_start, digest.hexdigest(), key)
        response = jsonify(_links(run))
        response.status_code = 202
        response.headers["Location"] = f"{bp.url_prefix}/runs/{run['run_id']}"
        response.headers["Idempotent-Replay"] = "false" if created else "true"
        return response

    @bp.get("/runs/<uuid:run_id>")
    def status(run_id):
        return jsonify(_links(service.get(g.organization_id, str(run_id))))

    @bp.get("/runs/<uuid:run_id>/predictions.csv")
    def predictions(run_id):
        return _csv(run_id, "predictions.csv")

    @bp.get("/runs/<uuid:run_id>/exclusions.csv")
    def exclusions(run_id):
        return _csv(run_id, "exclusions.csv")

    def _csv(run_id, name):
        path = service.result_file(g.organization_id, str(run_id), name)
        return send_file(path, mimetype="text/csv", as_attachment=True, download_name=name, conditional=False, etag=False)

    def _links(run: dict) -> dict:
        base = f"{bp.url_prefix}/runs/{run['run_id']}"
        done = run["status"] == "succeeded"
        return {**run, "score_semantics": SCORE_SEMANTICS,
                "links": {"self": base, "predictions": f"{base}/predictions.csv" if done else None, "exclusions": f"{base}/exclusions.csv" if done else None}}

    return bp


def _date(field: str) -> date:
    raw = request.form.get(field, "")
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            return date.fromisoformat(raw)
    except ValueError:
        pass
    raise ChurnError("INVALID_FIELD", f"Form field {field} must be a date such as 2020-09-22.", 400, {"field": field})
