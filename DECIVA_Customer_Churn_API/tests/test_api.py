import gzip
import io
import json
import threading
from pathlib import Path

import jsonschema
import pytest
import sample_data as sd
from conftest import KEY, REAL_MODEL, Api

from deciva_churn import runs as runs_module
from deciva_churn.app import create_app
from deciva_churn.config import Settings
from deciva_churn.openapi import build_openapi

ROOT = Path(__file__).resolve().parents[1]


def matches(name, value):
    """Validate against the published schema (nullable translated to JSON Schema)."""
    def convert(s):
        if isinstance(s, dict):
            s = {k: convert(v) for k, v in s.items()}
            if s.pop("nullable", False):
                return {"anyOf": [s, {"type": "null"}]}
            return s
        return [convert(v) for v in s] if isinstance(s, list) else s
    doc = convert(build_openapi())
    jsonschema.validate(value, {"$ref": f"#/components/schemas/{name}", "components": doc["components"]})


def test_full_run(app, api):
    r = api.submit()
    matches("Run", r.json)
    assert r.headers["Location"] == r.json["links"]["self"]
    run = api.wait(r)
    matches("Run", run)
    assert run["status"] == "succeeded" and run["counts"]["customers_scored"] == 50 and run["model"]["is_test_fixture"] is not REAL_MODEL
    csv = api.get(run["links"]["predictions"])
    lines = csv.data.decode().splitlines()
    assert csv.status_code == 200 and len(lines) - 1 == run["predictions"]["row_count"] == 50
    import hashlib
    assert hashlib.sha256(csv.data).hexdigest() == run["predictions"]["sha256"]
    assert all(l.startswith(f"org-a,{run['run_id']},") for l in lines[1:])
    assert len(api.get(run["links"]["exclusions"]).data.decode().splitlines()) == 11
    left = [p.name for p in app.extensions["deciva_churn"].folder(run["run_id"]).iterdir()]
    assert sorted(left) == ["exclusions.csv", "predictions.csv"]  # uploads and work files are gone


def test_gzip_equals_plain(api):
    a = api.wait(api.submit())
    b = api.wait(api.submit(transactions=sd.to_csv(sd.transactions(), gz=True), customers=sd.to_csv(sd.customers(), gz=True)))
    strip = lambda run: [l.split(",")[2:] for l in api.get(run["links"]["predictions"]).data.decode().splitlines()]
    assert strip(a) == strip(b)


def test_authentication(app):
    c = app.test_client()
    path = "/v1/churn/runs/00000000-0000-0000-0000-000000000000"
    for headers, status, code in (({}, 401, "UNAUTHORIZED"), ({"X-API-Key": "wrong", "X-Organization-Id": "a"}, 401, "UNAUTHORIZED"), ({"X-API-Key": KEY}, 400, "INVALID_ORGANIZATION"),
                                  ({"X-API-Key": KEY, "X-Organization-Id": "../b"}, 400, "INVALID_ORGANIZATION"), ({"X-API-Key": "second-key-9876543210", "X-Organization-Id": "a"}, 404, "RUN_NOT_FOUND")):
        r = c.get(path, headers=headers)
        assert (r.status_code, r.json["error"]["code"]) == (status, code)
        matches("ErrorResponse", r.json)
    assert c.post("/v1/churn/runs").status_code == 401
    assert c.get("/health").status_code == 200


def test_other_organization_sees_nothing(app, api):
    run = api.wait(api.submit(key="same-key"))
    other = Api(app.test_client(), org="org-b")
    for link in run["links"].values():
        r = other.get(link)
        assert r.status_code == 404 and r.json["error"]["code"] == "RUN_NOT_FOUND"
    mine = other.submit(key="same-key")  # the same key in another organization is a different run
    assert mine.json["run_id"] != run["run_id"] and mine.json["organization_id"] == "org-b"


def test_idempotency(api):
    first = api.submit(key="k1")
    again = api.submit(key="k1")
    assert again.json["run_id"] == first.json["run_id"] and again.headers["Idempotent-Replay"] == "true" and first.headers["Idempotent-Replay"] == "false"
    api.wait(first)
    assert api.submit(key="k1").json["status"] == "succeeded"
    r = api.submit(key="k1", as_of="2020-09-21", start="2020-03-26")
    assert (r.status_code, r.json["error"]["code"]) == (409, "IDEMPOTENCY_KEY_REUSED")
    assert api.submit(key="k 1").status_code == 400


def test_bad_requests(api):
    for kwargs, code in (({"as_of": "2020-9-22"}, "INVALID_FIELD"), ({"start": ""}, "INVALID_FIELD"), ({"as_of": "2999-01-01"}, "AS_OF_IN_FUTURE"), ({"drop": ("products",)}, "MISSING_FILE")):
        r = api.submit(**kwargs)
        assert (r.status_code, r.json["error"]["code"]) == (400, code)
        matches("ErrorResponse", r.json)
    assert api.client.get("/v1/churn/runs", headers=api.headers).status_code == 405


def test_failed_run_has_reason_and_no_results(app, api):
    run = api.wait(api.submit(transactions=sd.to_csv([{**r, "price": "20"} for r in sd.transactions()])))
    matches("Run", run)
    assert run["status"] == "failed" and run["error"]["code"] == "PRICE_UNIT_MISMATCH" and run["links"]["predictions"] is None
    r = api.get(run["links"]["self"] + "/predictions.csv")
    assert (r.status_code, r.json["error"]["code"]) == (409, "RUN_NOT_SUCCEEDED")
    assert api.wait(api.submit())["status"] == "succeeded"  # the worker is still alive


def test_internal_failure_is_redacted(api, monkeypatch, caplog):
    def boom(*a, **k):
        raise ValueError("customer 00000007 secret")
    monkeypatch.setattr(runs_module, "score_exports", boom)
    run = api.wait(api.submit())
    assert run["error"]["code"] == "INTERNAL_ERROR" and "00000007" not in json.dumps(run) + caplog.text


def test_concurrent_runs_stay_separate_and_queue_is_bounded(app, monkeypatch):
    gate, real = threading.Event(), runs_module.score_exports
    monkeypatch.setattr(runs_module, "score_exports", lambda *a, **k: (gate.wait(30), real(*a, **k))[1])
    results = {}

    def go(i):
        api = Api(app.test_client(), org=f"org-{i}")
        results[i] = (api, api.submit(transactions=sd.to_csv(sd.transactions(50 - i))))
    threads = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    [t.start() for t in threads]; [t.join() for t in threads]
    accepted = {i: v for i, v in results.items() if v[1].status_code == 202}
    refused = [v[1] for v in results.values() if v[1].status_code != 202]
    assert len(accepted) == 4 and [(r.status_code, r.json["error"]["code"], r.headers["Retry-After"]) for r in refused] == [(429, "BUSY", "60")] * 2
    gate.set()
    for i, (api, r) in accepted.items():
        run = api.wait(r)
        rows = api.get(run["links"]["predictions"]).data.decode().splitlines()[1:]
        assert len(rows) == 50 - i and all(x.startswith(f"org-{i},{run['run_id']},") for x in rows)
    folders = list(Path(app.extensions["deciva_churn"].root / "runs").iterdir())
    assert len(folders) == 4  # refused uploads leave nothing behind


def test_restart_recovers(settings):
    app = create_app(settings)
    service = app.extensions["deciva_churn"]
    done = Api(app.test_client()).wait(Api(app.test_client()).submit())
    service.stop()
    with service._db() as db:  # what a crash leaves behind: one running, one waiting, one unrecorded folder
        for run_id, status in (("11111111-1111-4111-8111-111111111111", "running"), ("22222222-2222-4222-8222-222222222222", "queued")):
            folder = service.folder(run_id) / "input"; folder.mkdir(parents=True)
            for name, rows in (("transactions", sd.transactions()), ("customers", sd.customers()), ("products", sd.products())):
                (folder / f"{name}.csv").write_bytes(sd.to_csv(rows))
            db.execute("INSERT INTO runs (run_id, organization_id, status, as_of_date, history_start, fingerprint, model, created_at) SELECT ?, 'org-a', ?, as_of_date, history_start, ?, model, created_at FROM runs WHERE run_id=?",
                       (run_id, status, run_id, done["run_id"]))
    (service.root / "runs" / "leftover").mkdir()
    app = create_app(settings)
    try:
        api = Api(app.test_client())
        interrupted = api.get("/v1/churn/runs/11111111-1111-4111-8111-111111111111").json
        assert (interrupted["status"], interrupted["error"]["code"]) == ("failed", "INTERRUPTED")
        waiting = api.get("/v1/churn/runs/22222222-2222-4222-8222-222222222222")
        waiting.status_code = 202
        assert api.wait(waiting)["status"] == "succeeded"
        assert api.get(done["links"]["predictions"]).status_code == 200
        assert not (service.root / "runs" / "leftover").exists()
    finally:
        app.extensions["deciva_churn"].stop()


def test_second_process_on_same_data_is_refused(app, settings):
    with pytest.raises(RuntimeError, match="already uses"):
        create_app(settings)


def test_retention(app, api):
    run = api.wait(api.submit())
    service = app.extensions["deciva_churn"]
    with service._db() as db:
        db.execute("UPDATE runs SET expires_at='2000-01-01T00:00:00.000Z'")
    service.cleanup()
    r = api.get(run["links"]["predictions"])
    assert (r.status_code, r.json["error"]["code"]) == (410, "RESULTS_EXPIRED")
    assert api.get(run["links"]["self"]).json["status"] == "expired" and not service.folder(run["run_id"]).exists()


def test_upload_limits(settings):
    from dataclasses import replace
    app = create_app(replace(settings, max_upload_mb=1, max_unpacked_mb=2))
    try:
        api = Api(app.test_client())
        r = api.submit(customers=b"x" * 2 ** 21)
        assert (r.status_code, r.json["error"]["code"]) == (413, "REQUEST_TOO_LARGE")
        run = api.wait(api.submit(transactions=gzip.compress(b"a" * 2 ** 23)))  # small to send, large to unpack
        assert run["error"]["code"] == "FILE_TOO_LARGE"
    finally:
        app.extensions["deciva_churn"].stop()


def test_model_problems_keep_the_service_up_but_not_ready(settings, tmp_path, model_dir, fixture_dir):
    import shutil
    from dataclasses import replace
    cases = {"TEST_MODEL_REFUSED": (fixture_dir, False)}
    for name, code in (("tampered", "MODEL_HASH_MISMATCH"), ("absent", "MODEL_ARTIFACT_MISSING")):
        shutil.copytree(model_dir, tmp_path / name)
        file = tmp_path / name / "churn_model.joblib"
        file.write_bytes(file.read_bytes() + b"x") if name == "tampered" else file.unlink()
        cases[code] = (tmp_path / name, True)
    for i, (code, (folder, allow)) in enumerate(cases.items()):
        app = create_app(replace(settings, model_dir=folder, allow_test_model=allow, data_dir=tmp_path / f"d{i}"))
        try:
            api = Api(app.test_client())
            r = api.client.get("/ready")
            matches("Readiness", r.json)
            assert (r.status_code, r.json["problem"]["code"]) == (503, code)
            r = api.submit()
            assert (r.status_code, r.json["error"]["code"], r.json["error"]["details"]["reason"]) == (503, "MODEL_NOT_READY", code)
        finally:
            app.extensions["deciva_churn"].stop()


def test_ready_and_openapi(app):
    c = app.test_client()
    matches("Readiness", c.get("/ready").json)
    doc = c.get("/openapi.json").json
    assert doc == json.loads((ROOT / "openapi.json").read_text(encoding="utf8")) == build_openapi()
    served = {r.rule.replace("<uuid:run_id>", "{run_id}") for r in app.url_map.iter_rules()}
    assert served == set(doc["paths"])
    r = c.get("/nope")
    assert r.status_code == 404
    matches("ErrorResponse", r.json)


def test_settings():
    with pytest.raises(ValueError):
        Settings.from_env({})
    s = Settings.from_env({"DECIVA_CHURN_API_KEYS": f"{KEY}, {KEY[::-1]}", "DECIVA_CHURN_PORT": "9000", "DECIVA_CHURN_ALLOW_TEST_MODEL": "0", "DECIVA_CHURN_MODEL_DIR": "m"})
    assert len(s.api_keys) == 2 and s.port == 9000 and s.allow_test_model is False and s.model_dir == Path("m").resolve()


def test_blueprint_works_in_a_shared_host(settings):
    """Later several model modules share one Flask app: the Blueprint must not own root addresses or app settings."""
    from flask import Flask
    from deciva_churn.api import create_blueprint
    from deciva_churn.runs import RunService
    host = Flask("shared")
    host.get("/health")(lambda: "host")
    service = RunService(settings).start()
    try:
        host.register_blueprint(create_blueprint(service))
        api = Api(host.test_client())
        assert api.wait(api.submit())["status"] == "succeeded" and host.test_client().get("/health").data == b"host"
        assert host.config["MAX_CONTENT_LENGTH"] is None
    finally:
        service.stop()
