"""Save the notebook's own features for one cut-off to Parquet (reference side of the parity check).

--limit/--seed reproduce the notebook's sample (test: 150000 / 242, validation: 150000 / 142).
"""
import argparse, time
from datetime import date, timedelta
from pathlib import Path
from notebook_reference import load

p = argparse.ArgumentParser()
p.add_argument("--cache", type=Path, required=True)
p.add_argument("--as-of", type=date.fromisoformat, required=True)
p.add_argument("--limit", type=int)
p.add_argument("--seed", type=int, default=42)
p.add_argument("--out", type=Path, required=True)
a = p.parse_args()
n = load(None, a.cache)
labeled = a.as_of + timedelta(days=n["HORIZON_DAYS"]) <= n["last"]
t = time.perf_counter()
sql = n["prepare_snapshot"](n["con"], a.as_of, labeled=labeled, limit=a.limit, seed=a.seed, with_customer_id=True)
n["con"].execute(f"COPY ({sql}) TO '{a.out.as_posix()}' (FORMAT parquet)")
print(a.as_of, "labeled", labeled, n["con"].execute(f"SELECT COUNT(*){', SUM(churn)' if labeled else ''} FROM '{a.out.as_posix()}'").fetchone(), f"{time.perf_counter()-t:.0f}s")
