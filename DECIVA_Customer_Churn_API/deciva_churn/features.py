"""The 80 model inputs. This is the training notebook's SQL (cells 9 and 13) without its label and sampling parts.

Input tables: tx (only rows inside the 180 days ending at the as-of date), cust, cust_profile.
`_bench` averages each article's price over ALL customers in the upload, so an export limited to
some customers changes the relative-price features of everyone.
"""
from __future__ import annotations

from datetime import date, timedelta

from .contract import LOOKBACK_DAYS

DISTINCT_DIMS = {"product_types": "pt", "departments": "dp", "colour_groups": "cl", "product_groups": "pg",
                 "garment_groups": "gg", "index_groups": "ig", "graphical_appearances": "ga"}
RATIO_DIMS = {"product_type": "pt", "department": "dp", "colour_group": "cl"}
MIX_DIMS = {"product_type": "pt", "department": "dp", "colour_group": "cl", "garment_group": "gg"}


def _product_sql(spec: dict, d90: str):
    agg = [f"COUNT(DISTINCT {col}) AS n_{k}" for k, col in DISTINCT_DIMS.items()]
    agg += [f"COUNT(DISTINCT {col}) * 1.0 / COUNT(*) AS {k}_diversity_ratio" for k, col in RATIO_DIMS.items()]
    agg += [f"COUNT(DISTINCT pt) FILTER (WHERE purchase_date > {d90}) AS product_types_last_90_days",
            f"COUNT(DISTINCT dp) FILTER (WHERE purchase_date > {d90}) AS departments_last_90_days"]
    agg += [f"COUNT(*) FILTER (WHERE ig = {int(k)}) * 1.0 / COUNT(*) AS index_group_{int(k)}_share" for k in spec["index_groups"]]
    agg += [f"COUNT(*) FILTER (WHERE pg = {int(k)}) * 1.0 / COUNT(*) AS product_group_{int(k)}_share" for k in spec["product_groups"]]
    ctes, joins, selects = [], [], []
    for label, col in MIX_DIMS.items():
        ctes.append(f"""mix_{col} AS (
            SELECT cid, MAX(n) * 1.0 / SUM(n) AS {label}_top_share,
                   -SUM((CAST(n AS DOUBLE) / t) * ln(CAST(n AS DOUBLE) / t)) AS {label}_entropy
            FROM (SELECT cid, n, SUM(n) OVER (PARTITION BY cid) AS t
                  FROM (SELECT cid, COUNT(*) AS n FROM _hist GROUP BY cid, COALESCE({col}, -1)))
            GROUP BY cid)""")
        joins.append(f"LEFT JOIN mix_{col} ON a.cid = mix_{col}.cid")
        selects.append(f"mix_{col}.{label}_top_share, mix_{col}.{label}_entropy")
    return ",\n          ".join(agg), ",\n    ".join(ctes), " ".join(joins), ", ".join(selects)


def build_feature_query(con, as_of: date, spec: dict) -> str:
    """Create the benchmark and history tables and return the query giving customer_id plus all features."""
    end = f"DATE '{as_of}'"
    d7, d30, d60, d90 = (f"DATE '{as_of - timedelta(days=d)}'" for d in (7, 30, 60, 90))
    window = f"purchase_date BETWEEN DATE '{as_of - timedelta(days=LOOKBACK_DAYS - 1)}' AND {end}"
    con.execute(f"CREATE OR REPLACE TEMP TABLE _bench AS SELECT aid, AVG(price) AS benchmark FROM tx WHERE {window} GROUP BY aid")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _hist AS
        SELECT t.cid, t.purchase_date, t.aid, t.price, t.ch, t.pt, t.dp, t.cl, t.gg, t.ig, t.ga, t.pg,
               t.price / NULLIF(b.benchmark, 0) AS rel_price
        FROM tx t JOIN _bench b ON t.aid = b.aid WHERE {window}""")
    agg, ctes, joins, selects = _product_sql(spec, d90)
    return f"""WITH a AS (
        SELECT cid,
          date_diff('day', MAX(purchase_date), {end}) AS recency_days,
          COUNT(*) AS purchase_frequency,
          SUM(price) AS monetary_value,
          AVG(price) AS average_purchase_price,
          COUNT(DISTINCT aid) AS unique_products_purchased,
          COUNT(DISTINCT purchase_date) AS active_purchase_days,
          date_diff('day', MIN(purchase_date), {end}) AS observed_tenure_days,
          COUNT(*) * 1.0 / COUNT(DISTINCT purchase_date) AS average_records_per_active_day,
          COUNT(DISTINCT aid) * 1.0 / COUNT(*) AS product_diversity_ratio,
          COUNT(*) FILTER (WHERE purchase_date > {d30}) AS purchases_last_30_days,
          COUNT(*) FILTER (WHERE purchase_date > {d60}) AS purchases_last_60_days,
          COUNT(*) FILTER (WHERE purchase_date > {d90}) AS purchases_last_90_days,
          SUM(CASE WHEN purchase_date > {d30} THEN price ELSE 0 END) AS spending_last_30_days,
          SUM(CASE WHEN purchase_date > {d90} THEN price ELSE 0 END) AS spending_last_90_days,
          COUNT(*) FILTER (WHERE purchase_date > {d30}) * 1.0 / COUNT(*) AS recent_purchase_share,
          COUNT(*) FILTER (WHERE dayofweek(purchase_date) IN (0,6)) * 1.0 / COUNT(*) AS weekend_purchase_share,
          COUNT(*) FILTER (WHERE purchase_date > {d7}) AS purchases_last_7_days,
          SUM(CASE WHEN purchase_date > {d7} THEN price ELSE 0 END) AS spending_last_7_days,
          COUNT(*) FILTER (WHERE purchase_date > {d60} AND purchase_date <= {d30}) AS previous_30_day_purchases,
          COUNT(DISTINCT purchase_date) FILTER (WHERE purchase_date > {d30}) AS active_days_last_30_days,
          COUNT(DISTINCT purchase_date) FILTER (WHERE purchase_date > {d90}) AS active_days_last_90_days,
          COUNT(*) FILTER (WHERE ch = 2) * 1.0 / COUNT(*) AS channel_2_share,
          SUM(CASE WHEN ch = 2 THEN price ELSE 0 END) / NULLIF(SUM(price), 0) AS channel_2_spending_share,
          CAST(COUNT(DISTINCT ch) > 1 AS INTEGER) AS is_multi_channel,
          MAX(price) AS maximum_purchase_price,
          STDDEV_SAMP(price) / NULLIF(AVG(price), 0) AS purchase_price_cv,
          AVG(rel_price) AS average_relative_price,
          STDDEV_SAMP(rel_price) AS relative_price_std,
          {agg}
        FROM _hist GROUP BY cid
    ), gaps AS (
        SELECT cid,
               date_diff('day', LAG(purchase_date) OVER (PARTITION BY cid ORDER BY purchase_date), purchase_date) AS gap,
               ROW_NUMBER() OVER (PARTITION BY cid ORDER BY purchase_date DESC) AS rev_rn
        FROM (SELECT DISTINCT cid, purchase_date FROM _hist)
    ), g AS (
        SELECT cid, AVG(gap) AS average_purchase_gap, STDDEV_SAMP(gap) / NULLIF(AVG(gap), 0) AS purchase_gap_cv,
               MIN(gap) AS minimum_purchase_gap, MAX(gap) AS maximum_purchase_gap, MAX(CASE WHEN rev_rn = 1 THEN gap END) AS last_purchase_gap
        FROM gaps GROUP BY cid
    ), {ctes}
    SELECT cu.customer_id, a.* EXCLUDE (cid), g.* EXCLUDE (cid),
           g.last_purchase_gap - g.average_purchase_gap AS gap_acceleration,
           a.purchases_last_30_days - a.previous_30_day_purchases AS purchase_change_30_days,
           a.recency_days / NULLIF(g.average_purchase_gap, 0) AS recency_to_gap_ratio,
           a.recency_days - g.average_purchase_gap AS days_overdue,
           a.spending_last_30_days / NULLIF(a.spending_last_90_days, 0) AS spending_momentum_30_90,
           a.purchases_last_30_days * 1.0 / NULLIF(a.purchases_last_90_days, 0) AS purchase_momentum_30_90,
           a.active_days_last_30_days * 1.0 / NULLIF(a.active_days_last_90_days, 0) AS active_days_momentum_30_90,
           a.monetary_value / NULLIF(a.active_purchase_days, 0) AS avg_spend_per_active_day,
           1.0 - (a.unique_products_purchased * 1.0 / NULLIF(a.purchase_frequency, 0)) AS repeat_article_rate,
           1.0 - (a.n_departments * 1.0 / NULLIF(a.purchase_frequency, 0)) AS repeat_department_rate,
           cp.* EXCLUDE (cid), {selects}
    FROM a JOIN cust cu ON a.cid = cu.cid LEFT JOIN g ON a.cid = g.cid LEFT JOIN cust_profile cp ON a.cid = cp.cid {joins}
    ORDER BY cu.customer_id"""
