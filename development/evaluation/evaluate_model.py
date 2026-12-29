"""Evaluates the INSTALLED model on real history. Never fits, tunes or recalibrates anything.

  accuracy  features at --as-of from --history (180 days before to 90 days after), matured labels, metrics,
            calibration, cohorts, baselines. With --sample (Parquet from export_reference_features.py) it first
            reproduces the notebook's reported test result.
  parity    scores --history and compares with the notebook's customer_churn_predictions.csv.
"""
import argparse, json, sys, tempfile
from datetime import date, timedelta
from pathlib import Path
import duckdb, numpy as np, pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "DECIVA_Customer_Churn_API"))
from deciva_churn.config import Settings
from deciva_churn.ingest import stage
from deciva_churn.model import ChurnModel, ModelUnavailable
from deciva_churn.scoring import connect, feature_batches

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("mode", choices=["accuracy", "parity"]); p.add_argument("--history", type=Path, required=True)
p.add_argument("--as-of", type=date.fromisoformat, required=True); p.add_argument("--sample", type=Path); p.add_argument("--reported", type=Path, help="customer_churn_predictions.csv")
p.add_argument("--model-dir", type=Path, default=ROOT / "DECIVA_Customer_Churn_API/model"); p.add_argument("--out", type=Path, required=True)
p.add_argument("--test-fixture", action="store_true", help="only proves that this script runs; the numbers are meaningless")
a = p.parse_args()
try:
    model = ChurnModel.load(a.model_dir, a.test_fixture)
except ModelUnavailable as e:
    sys.exit(f"BLOCKED: {e.code}: {e.message}")
HIGH = model.high


def features(as_of):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        s = Settings(api_keys=("x" * 16,)); con = connect(Path(tmp), s)
        stage(con, {"transactions": a.history, "customers": ROOT / "data/customers_cleaned.csv", "products": ROOT / "data/articles_cleaned.csv"}, as_of, as_of - timedelta(days=179), s, model.product_groups)
        f = pd.concat(feature_batches(con, as_of, model.product_spec, 100_000), ignore_index=True); con.close()
    return f


def basic(y, prob):
    y, prob = np.asarray(y), np.asarray(prob); pred = prob >= HIGH
    tp, fp, fn, tn = (int(x.sum()) for x in (pred & (y == 1), pred & (y == 0), ~pred & (y == 1), ~pred & (y == 0)))
    div = lambda n, d: n / d if d else None
    both = 0 < y.sum() < len(y)
    return dict(customers=len(y), prevalence=float(y.mean()), mean_predicted=float(prob.mean()), calibration_gap=float(prob.mean() - y.mean()), confusion=dict(tn=tn, fp=fp, fn=fn, tp=tp),
                flagged_share=float(pred.mean()), accuracy=(tp + tn) / len(y), precision=div(tp, tp + fp), recall=div(tp, tp + fn), f1=div(2 * tp, 2 * tp + fp + fn),
                false_positive_rate=div(fp, fp + tn), false_negative_rate=div(fn, fn + tp), roc_auc=roc_auc_score(y, prob) if both else None,
                average_precision=average_precision_score(y, prob) if both else None, brier=float(brier_score_loss(y, prob)))


def interval(y, prob, rounds=200):
    rng, y, prob, pred = np.random.default_rng(0), np.asarray(y), np.asarray(prob), np.asarray(prob) >= HIGH
    draws = {"calibration_gap": [], "recall": [], "false_positive_rate": []}
    for _ in range(rounds):
        i = rng.integers(0, len(y), len(y)); yy, pp, dd = y[i], prob[i], pred[i]
        draws["calibration_gap"].append(pp.mean() - yy.mean())
        if yy.sum(): draws["recall"].append(dd[yy == 1].mean())
        if (yy == 0).any(): draws["false_positive_rate"].append(dd[yy == 0].mean())
    return {k: [float(q) for q in np.percentile(v, [2.5, 97.5])] if v else None for k, v in draws.items()}


report = {"model": model.info(), "as_of": str(a.as_of), "note": "TEST FIXTURE: NUMBERS ARE MEANINGLESS" if a.test_fixture else "independently reproduced"}
f = features(a.as_of); f["prob"] = model.score(f)
if a.mode == "parity":
    r = pd.read_csv(a.reported, dtype={"customer_id": str}).merge(f[["customer_id", "prob"]], on="customer_id", how="outer", indicator=True)
    both = r[r._merge == "both"]; d = (both.churn_probability - both.prob).abs()
    report.update(only_reported=int((r._merge == "left_only").sum()), only_service=int((r._merge == "right_only").sum()), compared=len(both), max_difference=float(d.max()),
                  differences_above_0_000002=int((d > 2e-6).sum()), tier_differences=int((both.risk_tier != model.tiers(both.prob.to_numpy())).sum()))
    report["passed"] = report["only_reported"] == report["only_service"] == report["differences_above_0_000002"] == report["tier_differences"] == 0
else:
    end = a.as_of + timedelta(days=90)
    source = f"read_csv('{a.history.as_posix()}', header=true, all_varchar=true)"
    last = date.fromisoformat(duckdb.sql(f"SELECT MAX(transaction_date) FROM {source}").fetchall()[0][0])
    if last < end:
        sys.exit(f"Outcomes are not complete: sales end {last}, {end} is needed. Unfinished customers must not be counted as churned.")
    buyers = set(duckdb.sql(f"SELECT DISTINCT customer_id FROM {source} WHERE transaction_date > '{a.as_of}' AND transaction_date <= '{end}'").df().customer_id)
    f["churn"] = (~f.customer_id.isin(buyers)).astype(int)
    if a.sample:
        s = duckdb.sql(f"SELECT customer_id, churn FROM '{a.sample.as_posix()}'").df().merge(f[["customer_id", "prob", "churn"]], on="customer_id", suffixes=("_ref", ""))
        assert (s.churn_ref == s.churn).all()
        ev, got = json.loads((ROOT / "churn_outputs_v3/evaluation_metrics.json").read_text()), basic(s.churn, s.prob)
        c = got["confusion"]
        report["reproduction_of_reported_test"] = dict(rows=len(s), confusion_reported=ev["confusion_matrix"], confusion_reproduced=[[c["tn"], c["fp"]], [c["fn"], c["tp"]]],
            differences={k: got[g] - ev[k] for k, g in (("roc_auc", "roc_auc"), ("average_precision", "average_precision"), ("brier_score", "brier"), ("accuracy", "accuracy"), ("precision", "precision"), ("recall", "recall"))})
    y, prob = f.churn, f.prob
    report["definition_pr_auc"] = "average precision: sum over thresholds of (recall step) x precision"
    report["all_eligible"] = basic(y, prob)
    report["majority_baseline_accuracy"] = float(max(y.mean(), 1 - y.mean()))
    recency = f.sample(frac=1, random_state=0).sort_values("recency_days", ascending=False, kind="stable")
    ranked = f.sort_values("prob", ascending=False, kind="stable")
    report["outreach"] = [dict(contacted_share=k, contacted=int(len(f) * k), precision_model=float(ranked.churn.head(int(len(f) * k)).mean()), lift_model=float(ranked.churn.head(int(len(f) * k)).mean() / y.mean()),
                               precision_recency_rule=float(recency.churn.head(int(len(f) * k)).mean())) for k in (0.05, 0.1, 0.2)]
    report["recency_rule"] = dict(roc_auc=roc_auc_score(y, f.recency_days), average_precision=average_precision_score(y, f.recency_days))
    bins = pd.cut(prob, np.linspace(0, 1, 11), include_lowest=True)
    g = f.groupby(bins, observed=True).agg(customers=("churn", "size"), mean_predicted=("prob", "mean"), observed=("churn", "mean"))
    report["reliability"] = [dict(bin=str(i), **{k: float(v) for k, v in r.items()}) for i, r in g.iterrows()]
    cohorts = {"tenure_days": pd.cut(f.observed_tenure_days, [-1, 30, 90, 150, 179]), "active_days": pd.cut(f.active_purchase_days, [0, 1, 3, 6, 1000]),
               "recency_days": pd.cut(f.recency_days, [-1, 30, 60, 90, 179]), "channel": np.where(f.is_multi_channel == 1, "both", np.where(f.channel_2_share == 1, "online", "store")),
               "club_status": f.club_member_status_code.map({2: "ACTIVE", 1: "PRE-CREATE", 0: "LEFT CLUB"}).fillna("missing"), "age_band": pd.cut(f.customer_age, [0, 25, 35, 50, 100]).astype(object).where(f.customer_age.notna(), "missing").astype(str)}
    f["top10"] = f.prob.rank(ascending=False, method="first") <= int(len(f) * 0.1)  # recommended use: contact the 10% with the highest scores
    top = lambda x: dict(selected=int(x.top10.sum()), selected_share=float(x.top10.mean()), precision=float(x.churn[x.top10].mean()) if x.top10.any() else None,
                         share_of_churners_reached=float(x.top10[x.churn == 1].mean()))
    report["cohorts"] = {name: [dict(group=str(k), sparse=len(x) < 1000 or min(x.churn.sum(), (1 - x.churn).sum()) < 100, **basic(x.churn, x.prob), top_10_percent=top(x), ci95=interval(x.churn, x.prob)) for k, x in f.groupby(key, observed=True)] for name, key in cohorts.items()}
    hidden = f.copy(); hidden[["customer_fn_flag", "customer_active_flag", "club_member_status_code", "fashion_news_frequency_code"]] = np.nan
    report["exploratory_profile_fields_hidden"] = dict(note="Same model with end-of-data profile fields set to missing. Shows dependence, not the accuracy of a model trained without them.", **basic(y, model.score(hidden)))
a.out.write_text(json.dumps(report, indent=2, default=str)); print(json.dumps({k: v for k, v in report.items() if k != "cohorts"}, indent=1, default=str)[:3500])
