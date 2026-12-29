"""Loads the fitted bundle once per process, after checking its hash, and turns features into scores."""
from __future__ import annotations

import hashlib
import json
import logging
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from .contract import HORIZON_DAYS, LOOKBACK_DAYS

log = logging.getLogger("deciva_churn")


class ModelUnavailable(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


class ChurnModel:
    def __init__(self, bundle: dict, manifest: dict):
        self._model, self._calibrator, self.manifest = bundle["model"], bundle["calibrator"], manifest
        self.features: list[str] = manifest["features"]
        self.product_spec, self.product_groups = manifest["product_spec"], manifest["product_groups"]
        self.high, self.medium = manifest["high_threshold"], manifest["medium_threshold"]
        self.version, self.threshold_version = manifest["model_version"], manifest["threshold_version"]

    @classmethod
    def load(cls, model_dir: Path, allow_test_model: bool = False) -> "ChurnModel":
        manifest = json.loads((model_dir / "manifest.json").read_text(encoding="utf8"))
        path = model_dir / manifest["file"]
        if not path.is_file() or not manifest.get("sha256"):
            raise ModelUnavailable("MODEL_ARTIFACT_MISSING", f"{manifest['file']} is not installed. See model/README.md.")
        if manifest.get("is_test_fixture") and not allow_test_model:
            raise ModelUnavailable("TEST_MODEL_REFUSED", "The installed model is a synthetic test fixture.")
        if sha256(path) != manifest["sha256"]:  # joblib runs code while loading, so the check comes first
            raise ModelUnavailable("MODEL_HASH_MISMATCH", f"{manifest['file']} is not the file described in manifest.json.")
        try:
            import joblib
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                bundle = joblib.load(path)
                if hasattr(bundle["model"], "set_params"):
                    bundle["model"].set_params(device="cpu")
            for text in {str(w.message).split("\n")[0][:300] for w in caught}:  # for example another scikit-learn version
                log.warning("while loading the model: %s", text)
        except Exception as e:
            raise ModelUnavailable("MODEL_LOAD_FAILED", f"The model cannot be loaded with the installed packages ({type(e).__name__}).") from e
        problems = check_bundle(bundle, manifest)
        if problems:
            raise ModelUnavailable("MODEL_CONTENT_MISMATCH", "; ".join(problems))
        return cls(bundle, manifest)

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        """The notebook's matrix() and calibrated(): float32, infinities to missing, XGBoost, Platt scaling."""
        x = frame[self.features].astype("float32").replace([np.inf, -np.inf], np.nan)
        raw = np.asarray(self._model.predict_proba(x)[:, 1], dtype=float)
        if self._calibrator is None:
            return raw
        clipped = np.clip(raw, 1e-6, 1 - 1e-6)
        return self._calibrator.predict_proba(np.log(clipped / (1 - clipped)).reshape(-1, 1))[:, 1]

    def tiers(self, p: np.ndarray) -> np.ndarray:
        return np.where(p >= self.high, "High", np.where(p >= self.medium, "Medium", "Low"))

    def info(self) -> dict:
        return {"model_version": self.version, "threshold_version": self.threshold_version, "decision_threshold": self.high,
                "medium_threshold": self.medium, "horizon_days": HORIZON_DAYS, "lookback_days": LOOKBACK_DAYS,
                "artifact_sha256": self.manifest["sha256"], "is_test_fixture": bool(self.manifest.get("is_test_fixture"))}


def check_bundle(bundle: dict, manifest: dict) -> list[str]:
    """Differences between a bundle and what the notebook recorded about the selected model."""
    missing = {"model", "features", "calibrator", "product_spec", "high_threshold", "medium_threshold", "horizon_days", "lookback_days", "model_version"} - set(bundle)
    if missing:
        return [f"bundle has no {', '.join(sorted(missing))}"]
    problems = [f"{k} differs" for k in ("features", "product_spec", "horizon_days", "lookback_days", "model_version") if bundle[k] != manifest[k]]
    problems += [f"{k} differs" for k in ("high_threshold", "medium_threshold") if abs(bundle[k] - manifest[k]) > 1e-9]
    if list(getattr(bundle["model"], "classes_", [])) != [0, 1]:
        problems.append("classes are not [0, 1]")
    if (bundle["calibrator"] is not None) != manifest["calibrated"]:
        problems.append("calibrator differs")
    return problems
