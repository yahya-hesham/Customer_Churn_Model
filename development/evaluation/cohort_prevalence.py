"""Exploratory: real churn rate by customer group in the notebook's test sample. Describes the data, says nothing about the model.
    python cohort_prevalence.py --sample <Parquet from export_reference_features.py> --out <json>"""
import argparse, json
from pathlib import Path
import duckdb
p = argparse.ArgumentParser(); p.add_argument("--sample", type=Path, required=True); p.add_argument("--out", type=Path, required=True); a = p.parse_args()
GROUPS = {  # same groups as evaluate_model.py
    "tenure_days": "CASE WHEN observed_tenure_days<=30 THEN '000-030' WHEN observed_tenure_days<=90 THEN '031-090' WHEN observed_tenure_days<=150 THEN '091-150' ELSE '151-179' END",
    "active_days": "CASE WHEN active_purchase_days<=1 THEN '1' WHEN active_purchase_days<=3 THEN '2-3' WHEN active_purchase_days<=6 THEN '4-6' ELSE '7+' END",
    "recency_days": "CASE WHEN recency_days<=30 THEN '000-030' WHEN recency_days<=60 THEN '031-060' WHEN recency_days<=90 THEN '061-090' ELSE '091-179' END",
    "channel": "CASE WHEN is_multi_channel=1 THEN 'both' WHEN channel_2_share=1 THEN 'online' ELSE 'store' END",
    "club_status": "CASE club_member_status_code WHEN 2 THEN 'ACTIVE' WHEN 1 THEN 'PRE-CREATE' WHEN 0 THEN 'LEFT CLUB' ELSE 'missing' END",
    "age_band": "CASE WHEN customer_age IS NULL THEN 'missing' WHEN customer_age<=25 THEN '00-25' WHEN customer_age<=35 THEN '26-35' WHEN customer_age<=50 THEN '36-50' ELSE '51+' END"}
out = {}
for name, sql in GROUPS.items():
    rows = duckdb.sql(f"SELECT {sql} g, count(*) n, avg(churn) r FROM '{a.sample.as_posix()}' GROUP BY 1 ORDER BY 1").fetchall()
    out[name] = [dict(group=g, customers=n, churn_rate=round(r, 4), ci95_plus_minus=round(1.96 * (r * (1 - r) / n) ** .5, 4), sparse=n < 1000 or min(r, 1 - r) * n < 100) for g, n, r in rows]
    assert sum(x["customers"] for x in out[name]) == duckdb.sql(f"SELECT count(*) FROM '{a.sample.as_posix()}'").fetchall()[0][0]
a.out.write_text(json.dumps(out, indent=2)); [print(k, x) for k, v in out.items() for x in v]
