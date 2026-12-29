"""Run records (SQLite), one background worker, recovery and retention."""
from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .errors import ChurnError
from .model import ChurnModel, ModelUnavailable
from .scoring import score_exports

log = logging.getLogger("deciva_churn")
SCHEMA = """CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, organization_id TEXT NOT NULL, status TEXT NOT NULL, as_of_date TEXT NOT NULL, history_start TEXT NOT NULL,
  idempotency_key TEXT, fingerprint TEXT NOT NULL, model TEXT NOT NULL, created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
  expires_at TEXT, result TEXT, error TEXT, UNIQUE (organization_id, idempotency_key));
CREATE INDEX IF NOT EXISTS ix_runs_status ON runs (status, created_at);"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def later(days: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class RunService:
    """Owns data_dir. Exactly one process may use a data_dir; a second one refuses to start."""

    def __init__(self, settings):
        self.settings, self.root = settings, Path(settings.data_dir)
        self.model: ChurnModel | None = None
        self.model_problem: ModelUnavailable | None = None
        self._wake, self._stop, self._thread, self._lock_file = threading.Event(), threading.Event(), None, None
        try:
            self.model = ChurnModel.load(Path(settings.model_dir), settings.allow_test_model)
        except ModelUnavailable as e:
            self.model_problem = e
            log.warning("model not ready: %s", e.code)
        except (OSError, ValueError, KeyError) as e:
            self.model_problem = ModelUnavailable("MODEL_MANIFEST_INVALID", f"model/manifest.json cannot be used ({type(e).__name__}).")

    # ---- lifecycle
    def start(self) -> "RunService":
        (self.root / "runs").mkdir(parents=True, exist_ok=True)
        self._lock()
        with self._db() as db:
            db.executescript(SCHEMA)
            db.execute("PRAGMA journal_mode=WAL")
        self._recover()
        self.cleanup()
        self._thread = threading.Thread(target=self._work, name="churn-worker", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set(); self._wake.set()
        if self._thread:
            self._thread.join(timeout=60)
        if self._lock_file:
            self._lock_file.close()

    @property
    def ready(self) -> bool:
        return self.model is not None and self._thread is not None and self._thread.is_alive()

    def _lock(self):
        self._lock_file = (self.root / "worker.lock").open("a+")
        try:
            if os.name == "nt":
                import msvcrt
                self._lock_file.seek(0)
                msvcrt.locking(self._lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._lock_file.close()
            raise RuntimeError(f"Another churn service already uses {self.root}. Start one process per data folder.") from None

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.root / "runs.sqlite", timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    def folder(self, run_id: str) -> Path:
        return self.root / "runs" / run_id

    # ---- requests
    def new_folder(self) -> tuple[str, Path]:
        run_id = str(uuid.uuid4())
        path = self.folder(run_id) / "input"
        path.mkdir(parents=True)
        return run_id, path

    def busy(self) -> bool:
        with self._db() as db:
            return db.execute("SELECT COUNT(*) FROM runs WHERE status IN ('queued','running')").fetchone()[0] >= self.settings.max_active_runs

    def submit(self, run_id: str, organization_id: str, as_of: date, history_start: date, fingerprint: str, key: str | None) -> tuple[dict, bool]:
        """Returns (run, created). A repeated request gives the existing run and drops the new upload."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM runs WHERE organization_id=? AND idempotency_key=?", (organization_id, key)).fetchone() if key else db.execute(
                "SELECT * FROM runs WHERE organization_id=? AND fingerprint=? AND status IN ('queued','running')", (organization_id, fingerprint)).fetchone()
            problem = None
            if existing and existing["fingerprint"] != fingerprint:
                problem = ChurnError("IDEMPOTENCY_KEY_REUSED", "This Idempotency-Key was already used with different data.", 409)
            elif not existing and db.execute("SELECT COUNT(*) FROM runs WHERE status IN ('queued','running')").fetchone()[0] >= self.settings.max_active_runs:
                problem = busy_error()
            if existing or problem:
                db.execute("ROLLBACK")
                shutil.rmtree(self.folder(run_id), ignore_errors=True)
                if problem:
                    raise problem
                return self.view(existing), False
            db.execute("INSERT INTO runs (run_id, organization_id, status, as_of_date, history_start, idempotency_key, fingerprint, model, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                       (run_id, organization_id, "queued", str(as_of), str(history_start), key, fingerprint, json.dumps(self.model.info()), now()))
            db.execute("COMMIT")
            row = db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        self._wake.set()
        return self.view(row), True

    def get(self, organization_id: str, run_id: str) -> dict:
        with self._db() as db:
            row = db.execute("SELECT * FROM runs WHERE run_id=? AND organization_id=?", (run_id, organization_id)).fetchone()
        if not row:  # the same answer for "does not exist" and "belongs to someone else"
            raise ChurnError("RUN_NOT_FOUND", "This organization has no such run.", 404)
        return self.view(row)

    def result_file(self, organization_id: str, run_id: str, name: str) -> Path:
        run = self.get(organization_id, run_id)
        if run["status"] == "expired":
            raise ChurnError("RESULTS_EXPIRED", "The result files were deleted after the retention period. Submit a new run.", 410)
        if run["status"] != "succeeded":
            raise ChurnError("RUN_NOT_SUCCEEDED", f"The run is {run['status']}. Results exist only for succeeded runs.", 409)
        return self.folder(run_id) / name

    @staticmethod
    def view(row) -> dict:
        result = json.loads(row["result"]) if row["result"] else {}
        return {"run_id": row["run_id"], "organization_id": row["organization_id"], "status": row["status"], "as_of_date": row["as_of_date"],
                "history_start": row["history_start"], "created_at": row["created_at"], "started_at": row["started_at"], "finished_at": row["finished_at"],
                "expires_at": row["expires_at"], "model": json.loads(row["model"]), "counts": result.get("counts"), "warnings": result.get("warnings", []),
                "predictions": result.get("predictions"), "error": json.loads(row["error"]) if row["error"] else None}

    # ---- worker
    def _work(self):
        while not self._stop.is_set():
            self._wake.clear()
            try:
                while not self._stop.is_set() and (row := self._claim()):
                    self._execute(row)
                self.cleanup()
            except Exception:
                log.exception("worker loop error")
            self._wake.wait(timeout=3600)

    def _claim(self):
        with self._db() as db:
            return db.execute("""UPDATE runs SET status='running', started_at=? WHERE run_id=(SELECT run_id FROM runs WHERE status='queued'
                ORDER BY created_at LIMIT 1) RETURNING *""", (now(),)).fetchone()

    def _execute(self, row):
        run_id, folder = row["run_id"], self.folder(row["run_id"])
        error = result = None
        try:
            if self.model.info() != json.loads(row["model"]):
                raise ChurnError("MODEL_CHANGED", "The model was replaced while the run was waiting. Submit it again.")
            work = folder / "work"
            work.mkdir(exist_ok=True)
            files = {p.stem: p for p in (folder / "input").iterdir()}
            result = score_exports(files, date.fromisoformat(row["as_of_date"]), date.fromisoformat(row["history_start"]), self.model,
                                   self.settings, work, folder, row["organization_id"], run_id)
        except ChurnError as e:
            error = e.as_dict()
        except Exception as e:
            log.error("run %s failed: %s", run_id, type(e).__name__)  # the message may quote customer data
            error = {"code": "INTERNAL_ERROR", "message": "The run failed inside the service. See the service log for this run ID.", "details": {"type": type(e).__name__}}
        for name in ("input", "work"):
            shutil.rmtree(folder / name, ignore_errors=True)
        self._finish(run_id, result, error)
        log.info("run=%s organization=%s status=%s code=%s", run_id, row["organization_id"], "failed" if error else "succeeded", error and error["code"])

    def _finish(self, run_id, result=None, error=None):
        with self._db() as db:
            db.execute("UPDATE runs SET status=?, finished_at=?, expires_at=?, result=?, error=? WHERE run_id=?",
                       ("failed" if error else "succeeded", now(), later(self.settings.retention_days), result and json.dumps(result), error and json.dumps(error), run_id))

    def _recover(self):
        """After a crash: running runs fail as INTERRUPTED, waiting runs continue, unrecorded uploads are deleted."""
        with self._db() as db:
            active = db.execute("SELECT run_id, status FROM runs WHERE status IN ('queued','running')").fetchall()
            recorded = {r[0] for r in db.execute("SELECT run_id FROM runs")}
        for r in active:
            if r["status"] == "running" or not (self.folder(r["run_id"]) / "input").is_dir():
                shutil.rmtree(self.folder(r["run_id"]), ignore_errors=True)
                self._finish(r["run_id"], error={"code": "INTERRUPTED", "message": "The service stopped during this run. Submit it again with a new Idempotency-Key.", "details": {}})
        for path in (self.root / "runs").iterdir():
            if path.name not in recorded:
                shutil.rmtree(path, ignore_errors=True)

    def cleanup(self):
        with self._db() as db:
            for r in db.execute("SELECT run_id FROM runs WHERE status='succeeded' AND expires_at < ?", (now(),)).fetchall():
                db.execute("UPDATE runs SET status='expired' WHERE run_id=?", (r["run_id"],))
            for r in db.execute("SELECT run_id FROM runs WHERE status IN ('expired','failed')").fetchall():
                shutil.rmtree(self.folder(r["run_id"]), ignore_errors=True)  # a file being downloaded is removed next time
            db.execute("DELETE FROM runs WHERE status IN ('expired','failed') AND finished_at < ?", (later(-self.settings.metadata_days),))


def busy_error() -> ChurnError:
    return ChurnError("BUSY", "Too many runs are waiting. Try again later.", 429, retry_after=60)
