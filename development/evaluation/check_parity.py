"""Feature parity: service pipeline (from CSV files) against the notebook's own feature table."""
import argparse, json, sys, tempfile, time
from datetime import date, timedelta
from pathlib import Path
import numpy as np, pandas as pd, psutil
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "DECIVA_Customer_Churn_API"))
from deciva_churn.config import Settings
from deciva_churn.ingest import stage
from deciva_churn.scoring import connect, feature_batches

p = argparse.ArgumentParser()
p.add_argument("--transactions", type=Path, default=ROOT / "data/transactions_cleaned.csv"); p.add_argument("--reference", type=Path, required=True)
p.add_argument("--as-of", type=date.fromisoformat, required=True); p.add_argument("--save", type=Path)
a = p.parse_args()
manifest = json.loads((ROOT / "DECIVA_Customer_Churn_API/model/manifest.json").read_text(encoding="utf8"))
settings = Settings(api_keys=("x" * 16,), max_unpacked_mb=8192)
t = time.perf_counter()
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    con = connect(Path(tmp), settings)
    files = {"transactions": a.transactions, "customers": ROOT / "data/customers_cleaned.csv", "products": ROOT / "data/articles_cleaned.csv"}
    counts, warnings = stage(con, files, a.as_of, a.as_of - timedelta(days=179), settings, manifest["product_groups"])
    staged = time.perf_counter() - t
    mine = pd.concat(feature_batches(con, a.as_of, manifest["product_spec"], 100_000), ignore_index=True)
    con.close()
total = time.perf_counter() - t
if a.save: mine[["customer_id", *manifest["features"]]].to_pickle(a.save)
import duckdb
ref = duckdb.sql(f"SELECT * FROM '{a.reference.as_posix()}'").df().set_index("customer_id")
mine = mine.set_index("customer_id")
missing = len(ref.index.difference(mine.index))
m = mine.loc[ref.index, manifest["features"]].astype("float32").to_numpy(); r = ref[manifest["features"]].astype("float32").to_numpy()
nulls = int((np.isnan(m) != np.isnan(r)).sum())
diff = np.nan_to_num(np.abs(m - r)); rel = diff / np.maximum(np.nan_to_num(np.abs(r)), 1e-3)
worst = sorted(zip(rel.max(0), diff.max(0), (diff > 0).sum(0), manifest["features"]), reverse=True)[:6]
report = dict(as_of=str(a.as_of), reference_customers=len(ref), service_customers=len(mine), missing_customers=missing, features=80, null_pattern_differences=nulls,
    values_compared=int(m.size), exactly_equal=int(((m == r) | (np.isnan(m) & np.isnan(r))).sum()), max_absolute_difference=float(diff.max()), max_relative_difference=float(rel.max()),
    tolerance_relative=1e-5, passed=bool(missing == 0 and nulls == 0 and rel.max() <= 1e-5),
    worst=[dict(feature=f, relative=float(x), absolute=float(y), rows=int(z)) for x, y, z, f in worst],
    seconds_staging=round(staged, 1), seconds_total=round(total, 1), peak_memory_mb=round(psutil.Process().memory_info().peak_wset / 2**20), counts=counts, warnings=warnings)
(ROOT / f"development/reports/feature_parity_{a.as_of}.json").write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=1))
