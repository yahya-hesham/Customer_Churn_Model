"""Run on the PC that trained the model. Exports only; nothing is trained.

A) The notebook session is still open: paste this file into a new cell. It saves the fitted `bundle`.
B) The session is closed: run `python export_model_from_training_pc.py` inside the folder that contains churn_outputs_v3.
   Cell 29 of the notebook already saved churn_outputs_v3/churn_model.joblib there.

Send export_for_deciva.zip to the DECIVA workspace. It holds the model, the historical scores, and the hashes and package versions.
The scores contain customer IDs: do not publish the file.
"""
import hashlib, importlib.metadata as md, json, platform, zipfile
from pathlib import Path

out = Path.cwd() / "churn_outputs_v3"
model_file, scores = out / "churn_model.joblib", out / "customer_churn_predictions.csv"
if not model_file.is_file():
    if "bundle" not in globals():
        raise SystemExit(f"{model_file} does not exist and there is no fitted `bundle` in this session. Stop here and do not retrain.")
    import joblib
    joblib.dump(globals()["bundle"], model_file, compress=3)
info = {"python": platform.python_version(), "packages": {p: md.version(p) for p in ("xgboost", "scikit-learn", "numpy", "pandas", "joblib", "duckdb")},
        "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (model_file, scores) if p.is_file()}}
with zipfile.ZipFile("export_for_deciva.zip", "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("export_info.json", json.dumps(info, indent=2))
    for p in (model_file, scores):
        if p.is_file():
            z.write(p, p.name)
print(json.dumps(info, indent=2)); print("Created", Path("export_for_deciva.zip").resolve())
