"""Cut one export-sized CSV out of the full history: the 180 days ending at --as-of, optionally with later rows."""
import argparse
from datetime import date, timedelta
from pathlib import Path
import duckdb
ROOT = Path(__file__).resolve().parents[2]
p = argparse.ArgumentParser()
p.add_argument("--transactions", type=Path, default=ROOT / "data/transactions_cleaned.csv"); p.add_argument("--as-of", type=date.fromisoformat, required=True)
p.add_argument("--future", choices=["none", "real", "altered"], default="none"); p.add_argument("--out", type=Path, required=True)
a = p.parse_args()
last = a.as_of + timedelta(days=0 if a.future == "none" else 90)
price = f"CASE WHEN CAST(t_dat AS DATE) > DATE '{a.as_of}' THEN '0.5' ELSE price END" if a.future == "altered" else "price"
article = f"CASE WHEN CAST(t_dat AS DATE) > DATE '{a.as_of}' THEN '0108775015' ELSE article_id END" if a.future == "altered" else "article_id"
con = duckdb.connect(); con.execute("SET memory_limit='4GB'"); con.execute("SET threads=5"); con.execute("SET preserve_insertion_order=false")
print(con.execute(f"""COPY (SELECT customer_id, t_dat AS transaction_date, {article} AS article_id, {price} AS price, sales_channel_id
  FROM read_csv('{a.transactions.as_posix()}', header=true, all_varchar=true)
  WHERE t_dat BETWEEN '{a.as_of - timedelta(days=179)}' AND '{last}') TO '{a.out.as_posix()}' (HEADER)""").fetchone())
