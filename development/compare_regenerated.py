"""Compares a regenerated model with everything the original run saved. Trains nothing.
    python development/compare_regenerated.py --run <folder of regenerate_model.py> --out <json>"""
import argparse, json, re, shutil, subprocess, sys, tempfile
from pathlib import Path
import joblib, numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[1]; OLD = ROOT / "churn_outputs_v3"
p = argparse.ArgumentParser(); p.add_argument("--run", type=Path, required=True); p.add_argument("--out", type=Path, required=True); a = p.parse_args()
new, old = (json.loads((d / "evaluation_metrics.json").read_text(encoding="utf8")) for d in (a.run, OLD))
bundle = joblib.load(a.run / "churn_model.joblib"); manifest = json.loads((ROOT / "DECIVA_Customer_Churn_API/model/manifest.json").read_text(encoding="utf8"))
r = {"test_metrics": {k: dict(original=old[k], regenerated=new[k], difference=new[k] - old[k]) for k in old if isinstance(old[k], float)},
     "other_fields_equal": {k: old[k] == new[k] for k in old if not isinstance(old[k], float) and k != "confusion_matrix"},
     "confusion_matrix": dict(original=old["confusion_matrix"], regenerated=new["confusion_matrix"], customers_moved=int(np.abs(np.subtract(new["confusion_matrix"], old["confusion_matrix"])).sum() // 2)),
     "features_equal": bundle["features"] == manifest["features"], "product_spec_equal": bundle["product_spec"] == manifest["product_spec"]}
s_old, s_new = (pd.read_csv(d / "split_summary.csv") for d in (OLD, a.run)); r["split_equal"] = bool(s_old.drop(columns="churn_rate").equals(s_new.drop(columns="churn_rate")))
r["data_quality_equal"] = json.loads((OLD / "data_inspection.json").read_text()) == json.loads((a.run / "data_inspection.json").read_text())
c = pd.read_csv(OLD / "model_comparison.csv").merge(pd.read_csv(a.run / "model_comparison.csv"), on=["model", "variant"], suffixes=("_original", "_regenerated"))
r["all_candidates_validation"] = c[["model", "variant", *(f"{m}_{s}" for m in ("trees", "average_precision", "roc_auc") for s in ("original", "regenerated"))]].to_dict("records")
fi = pd.read_csv(OLD / "feature_importance.csv").merge(pd.read_csv(a.run / "feature_importance.csv"), on="feature", suffixes=("_o", "_n"))
r["importance"] = dict(gain_correlation=float(np.corrcoef(fi.gain_o, fi.gain_n)[0, 1]), gain_max_relative_difference=float(((fi.gain_n - fi.gain_o).abs() / fi.gain_o.clip(lower=1)).max()), top5_original=fi.sort_values("importance_mean_o", ascending=False).feature.head(5).tolist(), top5_regenerated=fi.sort_values("importance_mean_n", ascending=False).feature.head(5).tolist())
# the ten customer scores and the self-test score that are still visible in the notebook's saved output
nb = json.loads((ROOT / "Customer_Churn_Prediction_XGB_V3.ipynb").read_text(encoding="utf8"))
text = lambda i: "\n".join("".join(o.get("text", o.get("data", {}).get("text/plain", ""))) for o in nb["cells"][i]["outputs"])
ids = dict(re.findall(r"^(\d)\s+([0-9a-f]{20,})\.\.\.", text(29), re.M)); probs = {k: (float(v), t) for k, v, t in re.findall(r"^(\d)\s+(0\.\d+)\s+(High|Medium|Low)", text(29), re.M)}
scores = pd.read_csv(a.run / "customer_churn_predictions.csv"); r["customers_scored"] = len(scores); rows = []
for k, prefix in ids.items():
    m = scores[scores.customer_id.str.startswith(prefix)]; assert len(m) == 1
    rows.append(dict(original=probs[k][0], regenerated=float(m.churn_probability.iloc[0]), difference=round(float(m.churn_probability.iloc[0]) - probs[k][0], 6), same_tier=m.risk_tier.iloc[0] == probs[k][1]))
r["ten_saved_customer_scores"] = rows
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    shutil.copy(OLD / "churn_backend_service.py", t); shutil.copy(a.run / "churn_model.joblib", t)
    q = subprocess.run([sys.executable, str(Path(t) / "churn_backend_service.py"), "--self-test"], capture_output=True, text=True, cwd=t)
    first = lambda s: float(re.search(r'"churn_probability": ([\d.]+)', s)[1])
    r["self_test_score"] = dict(original=first(text(33)), regenerated=first(q.stdout) if q.returncode == 0 else q.stderr[-500:])
r["regeneration"] = json.loads((a.run / "regeneration_info.json").read_text())
a.out.write_text(json.dumps(r, indent=2), encoding="utf8"); print(json.dumps(r, indent=1))
