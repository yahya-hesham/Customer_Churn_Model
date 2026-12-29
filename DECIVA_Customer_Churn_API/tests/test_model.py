import copy
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from deciva_churn.config import PACKAGE_ROOT
from deciva_churn.model import ChurnModel, ModelUnavailable, check_bundle

MANIFEST = json.loads((PACKAGE_ROOT / "model/manifest.json").read_text(encoding="utf8"))


def test_manifest_matches_the_notebook_record():
    assert len(MANIFEST["features"]) == 80 and MANIFEST["high_threshold"] == pytest.approx(0.16495995506812525)
    names = [f"index_group_{k}_share" for k in MANIFEST["product_spec"]["index_groups"]] + [f"product_group_{k}_share" for k in MANIFEST["product_spec"]["product_groups"]]
    assert [f for f in MANIFEST["features"] if f in names] == names
    assert list(MANIFEST["product_groups"]) == sorted(MANIFEST["product_groups"]) and MANIFEST["product_groups"]["Garment Upper body"] == 8


def test_scoring_steps(model, model_dir):
    """Same result as the notebook's matrix() + calibrated(), written out by hand."""
    bundle = joblib.load(model_dir / "churn_model.joblib")
    bundle["model"].set_params(device="cpu")  # as the service does; a graphics card differs in the 7th decimal
    x = pd.DataFrame(np.random.default_rng(1).normal(20, 30, (50, 80)), columns=model.features)
    x.iloc[0, 0], x.iloc[1, 1] = np.inf, np.nan
    raw = bundle["model"].predict_proba(x.astype("float32").replace([np.inf, -np.inf], np.nan))[:, 1].astype(float)
    expected = bundle["calibrator"].predict_proba(np.log(raw / (1 - raw)).reshape(-1, 1))[:, 1]
    np.testing.assert_allclose(model.score(x[model.features[::-1]]), expected, rtol=1e-12)  # column order does not matter
    assert list(model.tiers(np.array([model.high, model.high - 1e-8, model.medium, model.medium - 1e-8]))) == ["High", "Medium", "Medium", "Low"]


def test_different_bundle_is_refused(model_dir):
    manifest = json.loads((model_dir / "manifest.json").read_text(encoding="utf8"))
    good = joblib.load(model_dir / "churn_model.joblib")
    assert check_bundle(good, manifest) == []
    for key, value in (("features", good["features"][::-1]), ("high_threshold", 0.4), ("horizon_days", 30), ("calibrator", None)):
        assert check_bundle({**copy.copy(good), key: value}, manifest)
    assert check_bundle({k: v for k, v in good.items() if k != "product_spec"}, manifest) == ["bundle has no product_spec"]


@pytest.mark.skipif(not (PACKAGE_ROOT / "model" / MANIFEST["file"]).is_file(), reason="BLOCKED: the approved churn_model.joblib is not installed")
def test_approved_model_loads():
    try:
        model = ChurnModel.load(PACKAGE_ROOT / "model")
    except ModelUnavailable as e:
        pytest.fail(e.message)
    assert model.version == "churn_v3_xgb_full" and np.isfinite(model.score(pd.DataFrame([[np.nan] * 80], columns=model.features))).all()


def test_installer(tmp_path, fixture_dir):
    model_dir = fixture_dir
    from install_model import install
    folder = tmp_path / "model"; folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({**MANIFEST, "sha256": None}), encoding="utf8")
    with pytest.raises(SystemExit, match="MODEL_CONTENT_MISMATCH"):  # the fixture is not the approved model
        install(model_dir / "churn_model.joblib", None, folder)
    assert not (folder / "churn_model.joblib").exists() and json.loads((folder / "manifest.json").read_text())["sha256"] is None
    with pytest.raises(SystemExit, match="Wrong file"):
        install(model_dir / "churn_model.joblib", "0" * 64, folder)
    approved = {**{k: v for k, v in joblib.load(model_dir / "churn_model.joblib").items()}, **{k: MANIFEST[k] for k in ("model_version", "high_threshold", "medium_threshold")}}
    joblib.dump(approved, tmp_path / "ok.joblib")
    assert install(tmp_path / "ok.joblib", None, folder)["model_version"] == "churn_v3_xgb_full"
