"""Model-free audit on the real history: split reproduction, label maturity, profile-attribute leakage, baselines.

Nothing is fitted. Writes development/reports/data_audit.json.
"""
import argparse, json
from datetime import timedelta
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from notebook_reference import ROOT, load

p = argparse.ArgumentParser(); p.add_argument("--cache", type=Path, required=True); a = p.parse_args()
n = load(None, a.cache); con = n["con"]; H, L, SEED = n["HORIZON_DAYS"], n["LOOKBACK_DAYS"], n["SEED"]
train, val, test = n["make_dates"](n["first"], n["last"])
snaps = [(d, "train", 350_000, SEED + i) for i, d in enumerate(train)] + [(val, "validation", 150_000, SEED + 100), (test, "test", 150_000, SEED + 200)]
hist = pd.read_csv(ROOT / "churn_outputs_v3/split_summary.csv")
report = {"splits": [], "profile_leakage": [], "overlap": {}}
for d, role, limit, seed in snaps:
    s = f"DATE '{d - timedelta(days=L - 1)}'"; e = f"DATE '{d}'"; f = f"DATE '{d + timedelta(days=H)}'"
    con.execute(f"""CREATE OR REPLACE TEMP TABLE pop AS
      WITH h AS (SELECT cid, MAX(purchase_date) last_d, COUNT(*) n_tx, COUNT(DISTINCT purchase_date) AS active_days, MIN(purchase_date) first_d
                 FROM tx WHERE purchase_date BETWEEN {s} AND {e} GROUP BY cid),
           fu AS (SELECT DISTINCT cid FROM tx WHERE purchase_date > {e} AND purchase_date <= {f})
      SELECT h.*, date_diff('day', last_d, {e}) recency, (fu.cid IS NULL)::INT churn, c.customer_id,
             row_number() OVER (ORDER BY hash(c.customer_id, {seed}), c.customer_id) ord
      FROM h JOIN cust c USING (cid) LEFT JOIN fu USING (cid)""")
    con.execute(f"CREATE OR REPLACE TEMP TABLE s_{d:%Y%m%d} AS SELECT cid, recency, active_days, churn FROM pop WHERE ord <= {limit}")
    rows, churn = con.execute(f"SELECT COUNT(*), SUM(churn)::INT FROM s_{d:%Y%m%d}").fetchone()
    expected = int(hist[hist.snapshot_date == str(d)].churn_count.sum())
    elig, pop_rate, ever = con.execute(f"SELECT COUNT(*), AVG(churn), (SELECT COUNT(DISTINCT cid) FROM tx WHERE purchase_date <= {e}) FROM pop").fetchone()
    report["splits"].append(dict(role=role, as_of=str(d), sampled=rows, churn_reproduced=churn, churn_reported=expected, match=churn == expected,
        eligible=elig, eligible_churn_rate=pop_rate, customers_with_any_history=ever, coverage_of_known_customers=elig / ever))
    # Same recency/activity cell, different end-of-data profile value: does the later attribute separate outcomes?
    for col, hi, lo in [("club_member_status_code", 2, 1), ("customer_active_flag", 1, 0), ("customer_fn_flag", 1, 0)]:
        g = con.execute(f"""SELECT recency // 15 r, LEAST(active_days, 6) AS k, COUNT(*) FILTER (WHERE x={hi}) n1, AVG(churn) FILTER (WHERE x={hi}) c1,
              COUNT(*) FILTER (WHERE x={lo}) n0, AVG(churn) FILTER (WHERE x={lo}) c0
              FROM (SELECT p.*, cp.{col} x FROM pop p JOIN cust_profile cp USING (cid)) GROUP BY 1,2 HAVING n1 > 0 AND n0 > 0""").df()
        w = g.n0 / g.n0.sum()
        raw = con.execute(f"SELECT AVG(churn) FILTER (WHERE x={hi}), AVG(churn) FILTER (WHERE x={lo}), COUNT(*) FILTER (WHERE x={lo}) FROM (SELECT p.churn, cp.{col} x FROM pop p JOIN cust_profile cp USING (cid))").fetchone()
        report["profile_leakage"].append(dict(as_of=str(d), role=role, attribute=col, value_high=hi, value_low=lo, n_low=int(raw[2]),
            churn_high=raw[0], churn_low=raw[1], matched_gap=float(((g.c0 - g.c1) * w).sum())))
names = [f"s_{d:%Y%m%d}" for d, *_ in snaps]
tr = " UNION ALL ".join(f"SELECT cid FROM {x}" for x in names[:6])
report["overlap"] = dict(zip(["train_rows", "train_unique_customers"], con.execute(f"SELECT COUNT(*), COUNT(DISTINCT cid) FROM ({tr})").fetchone()))
report["overlap"]["test_customers_also_in_train"] = con.execute(f"SELECT COUNT(*) FROM {names[7]} WHERE cid IN ({tr})").fetchone()[0]
report["overlap"]["test_customers_also_in_validation"] = con.execute(f"SELECT COUNT(*) FROM {names[7]} WHERE cid IN (SELECT cid FROM {names[6]})").fetchone()[0]
v, t = (con.execute(f"SELECT recency, churn FROM {x}").df() for x in names[6:])
best = max(range(180), key=lambda c: ((v.recency >= c) == v.churn).mean())  # chosen on validation only
pred = t.recency >= best; tp = int((pred & (t.churn == 1)).sum()); fp = int((pred & (t.churn == 0)).sum()); fn = int((~pred & (t.churn == 1)).sum())
top = t.sample(frac=1, random_state=0).sort_values("recency", ascending=False, kind="stable").head(15000)
report["baselines_on_test_2020_06_24"] = dict(rows=len(t), prevalence=t.churn.mean(), majority_accuracy=max(t.churn.mean(), 1 - t.churn.mean()),
    recency_rule=dict(rule=f"churn if recency_days >= {best} (cut-off chosen on 2020-03-26)", accuracy=float((pred == t.churn).mean()), precision=tp/(tp+fp), recall=tp/(tp+fn),
        roc_auc=roc_auc_score(t.churn, t.recency), average_precision=average_precision_score(t.churn, t.recency), precision_top_10pct=top.churn.mean(), lift_top_10pct=top.churn.mean()/t.churn.mean()))
out = ROOT / "development/reports/data_audit.json"; out.write_text(json.dumps(report, indent=2, default=float))
print(json.dumps(report, indent=1, default=lambda x: round(float(x), 4)))
