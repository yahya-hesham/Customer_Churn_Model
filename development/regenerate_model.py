"""Rebuilds churn_model.joblib by running the notebook's OWN cells, unchanged, in their original order.

    python development/regenerate_model.py --out <empty work folder with 5 GB free>

Data, features, split, seeds, candidates, choice of the winner, calibration and thresholds all come from the notebook.
Only two settings are replaced: the output folder, so that churn_outputs_v3 keeps the original results, and DuckDB's memory limit.
Skipped cells: 25 (robustness check: trains other models, does not change this one), 31 and 33 (Excel file, old FastAPI script).
Needs requirements-notebook.txt and, to match the original run, an NVIDIA GPU.
"""
import argparse, hashlib, importlib.metadata as md, json, platform, subprocess, time
from datetime import datetime, timezone
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
ROOT = Path(__file__).resolve().parents[1]
CELLS = [3, 4, 6, 7, 9, 11, 13, 14, 16, 17, 19, 21, 23, 27, 29]
p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("--out", type=Path, required=True); p.add_argument("--memory", default="6GB"); a = p.parse_args()
out = a.out.resolve(); out.mkdir(parents=True, exist_ok=True)
notebook = ROOT / "Customer_Churn_Prediction_XGB_V3.ipynb"
cells = ["".join(c["source"]) for c in json.loads(notebook.read_text(encoding="utf8"))["cells"]]
import os
os.chdir(ROOT)  # the notebook reads data/... relative to its own folder
ns = {"__name__": "__main__", "display": lambda x: print(x, flush=True)}
start = time.time()
for i in CELLS:
    print(f"--- notebook cell {i} ({time.time() - start:.0f} s)", flush=True)
    exec(compile(cells[i], f"notebook-cell-{i}", "exec"), ns)
    if i == 4:
        ns.update(OUTPUT_DIR=out, DUCKDB_MEMORY=a.memory)
ns["con"].close()
sha = lambda f: hashlib.sha256(f.read_bytes()).hexdigest()
gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip() if ns["XGB_DEVICE"] == "cuda" else None
info = {"origin": "REGENERATED from the notebook. Not the original file.", "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "model_version": ns["MODEL_VERSION"],
        "device": ns["XGB_DEVICE"], "gpu": gpu, "python": platform.python_version(), "platform": platform.platform(),
        "packages": {n: md.version(n) for n in ("xgboost", "scikit-learn", "numpy", "pandas", "scipy", "joblib", "duckdb")},
        "sha256": {n: sha(out / n) for n in ("churn_model.joblib", "customer_churn_predictions.csv")}, "notebook_cells": CELLS, "seconds": round(time.time() - start)}
(out / "regeneration_info.json").write_text(json.dumps(info, indent=2), encoding="utf8"); print(json.dumps(info, indent=1))
