"""Real-data cut-off regression: the same as-of date with later sales removed, present, and altered."""
import argparse, json, sys, tempfile
from datetime import date, timedelta
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "DECIVA_Customer_Churn_API"))
from deciva_churn.config import Settings
from deciva_churn.ingest import stage
from deciva_churn.scoring import connect, feature_batches
p = argparse.ArgumentParser(); p.add_argument("--as-of", type=date.fromisoformat, required=True)
p.add_argument("--file", type=Path, required=True); p.add_argument("--out", type=Path, required=True)
a = p.parse_args()
m = json.loads((ROOT / "DECIVA_Customer_Churn_API/model/manifest.json").read_text(encoding="utf8"))
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    con = connect(Path(tmp), Settings(api_keys=("x" * 16,), memory_limit="3GB", threads=4))
    counts, warnings = stage(con, {"transactions": a.file, "customers": ROOT / "data/customers_cleaned.csv", "products": ROOT / "data/articles_cleaned.csv"},
                             a.as_of, a.as_of - timedelta(days=179), Settings(api_keys=("x" * 16,)), m["product_groups"])
    f = pd.concat(feature_batches(con, a.as_of, m["product_spec"], 100_000), ignore_index=True)[["customer_id", *m["features"]]]
    con.close()
f.to_pickle(a.out)
print(json.dumps({"file": a.file.name, "customers": len(f), "rows": counts["transaction_rows_received"], "ignored_future_rows": counts["transaction_rows_after_as_of"], "warnings": [w["code"] for w in warnings]}))
