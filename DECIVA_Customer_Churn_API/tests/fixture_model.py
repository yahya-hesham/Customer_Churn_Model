"""A stand-in model for software tests. It learns random noise, so its scores mean nothing.

It exists because the tests need a real XGBoost + LogisticRegression bundle with the same shape as the approved one.
The service refuses it unless DECIVA_CHURN_ALLOW_TEST_MODEL=1.
    python tests/fixture_model.py <empty folder>
"""
import json
import sys
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from deciva_churn.model import sha256  # noqa: E402


def build(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((ROOT / "model/manifest.json").read_text(encoding="utf8"))
    rng = np.random.default_rng(0)
    x = rng.gamma(1.0, 20.0, (400, len(manifest["features"]))).astype("float32")
    y = (rng.random(400) < 0.5).astype(int)
    model = XGBClassifier(n_estimators=8, max_depth=3, tree_method="hist", random_state=0).fit(x, y)
    raw = np.clip(model.predict_proba(x)[:, 1], 1e-6, 1 - 1e-6)
    calibrator = LogisticRegression().fit(np.log(raw / (1 - raw)).reshape(-1, 1), y)
    manifest.update(model_version="TEST-FIXTURE-NOT-A-MODEL", threshold_version="test", is_test_fixture=True, high_threshold=0.5, medium_threshold=0.45)
    joblib.dump({"model": model, "calibrator": calibrator, **{k: manifest[k] for k in (
        "features", "product_spec", "horizon_days", "lookback_days", "model_version", "high_threshold", "medium_threshold")}}, folder / manifest["file"])
    manifest["sha256"] = sha256(folder / manifest["file"])
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    return folder


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
