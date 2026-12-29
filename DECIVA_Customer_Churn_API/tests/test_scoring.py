"""Data rules, cut-off and feature values. Synthetic data only."""
import math
from datetime import date, timedelta

import pytest
import sample_data as sd

from deciva_churn.errors import ChurnError
from deciva_churn.features import build_feature_query
from deciva_churn.ingest import stage
from deciva_churn.scoring import connect


def line(customer, day, article="0100000000", price="0.02", channel=1, **extra):
    return {"customer_id": customer, "transaction_date": str(day), "article_id": article, "price": price, "sales_channel_id": channel, **extra}


def codes(summary):
    return {w["code"] for w in summary["warnings"]}


def features(tmp_path, settings, model, transactions, customers=None, as_of=sd.AS_OF):
    work = tmp_path / "features"
    work.mkdir()
    files = {}
    for name, rows in (("transactions", transactions), ("customers", customers or sd.customers()), ("products", sd.products())):
        files[name] = work / f"{name}.csv"
        files[name].write_bytes(sd.to_csv(rows))
    con = connect(work, settings)
    try:
        stage(con, files, as_of, as_of - timedelta(179), settings, model.product_groups)
        return con.execute(build_feature_query(con, as_of, model.product_spec)).df().set_index("customer_id")
    finally:
        con.close()


def test_counts_ids_and_exclusions(score):
    summary, rows = score()
    c = summary["counts"]
    assert (c["customers_known"], c["customers_eligible"], c["customers_scored"], len(rows)) == (60, 50, 50, 50)
    assert c["excluded_by_reason"] == {"NO_PURCHASE_IN_LAST_180_DAYS": 5, "NO_PURCHASE_ON_OR_BEFORE_AS_OF": 5}
    assert "00000007" in rows and "00000055" not in rows
    assert sum(c["by_risk_tier"].values()) == 50 and c["predicted_churn"] == sum(r["predicted_churn"] == "1" for r in rows.values())
    assert all(0 <= float(r["churn_probability"]) <= 1 for r in rows.values())


def test_future_rows_never_change_a_score(score):
    base = sd.transactions()
    future = [{**line(f"{i % 60:08d}", sd.AS_OF + timedelta(1 + i % 90), price="0.5", channel=2), "transaction_line_id": f"F{i}", "quantity": 9} for i in range(400)]
    changed = [{**r, "price": "0.001"} for r in future]
    _, a = score(base)
    s, b = score(base + future)
    _, c = score(base + changed)
    assert a == b == c
    assert s["counts"]["transaction_rows_after_as_of"] == 400 and "FUTURE_ROWS_IGNORED" in codes(s)


def test_window_boundaries(score):
    fill = sd.transactions(50)
    extra = [line("first-day", sd.AS_OF - timedelta(179)), line("too-early", sd.AS_OF - timedelta(180)), line("last-day", sd.AS_OF), line("next-day", sd.AS_OF + timedelta(1))]
    summary, rows = score(fill + extra)
    assert {"first-day", "last-day"} <= set(rows) and not {"too-early", "next-day"} & set(rows)
    assert summary["counts"]["excluded_by_reason"]["NO_PURCHASE_ON_OR_BEFORE_AS_OF"] == 10  # customers 50..59 are only in the customers file


def test_new_future_only_customer_is_not_reported(score):
    """A customer known only from rows after the cut-off must not leak into the run at all."""
    summary, _ = score(sd.transactions() + [line("later", sd.AS_OF + timedelta(3))])
    assert summary["counts"]["customers_known"] == 60


def test_hand_calculated_features(tmp_path, settings, model):
    d = sd.AS_OF
    rows = sd.transactions(50) + [line("h", d - timedelta(40), price="0.10", channel=1), line("h", d - timedelta(30), price="0.20", channel=2),
                                  line("h", d - timedelta(29), price="0.30", channel=2), line("h", d - timedelta(9), article="0100000001", price="0.40", channel=2)]
    f = features(tmp_path, settings, model, rows).loc["h"]
    assert (f.recency_days, f.purchase_frequency, f.active_purchase_days, f.observed_tenure_days) == (9, 4, 4, 40)
    assert (f.purchases_last_30_days, f.previous_30_day_purchases, f.purchase_change_30_days) == (2, 2, 0)  # day -30 is outside "last 30"
    assert f.monetary_value == pytest.approx(1.0, rel=1e-6) and f.maximum_purchase_price == pytest.approx(0.4)
    assert f.average_purchase_gap == pytest.approx((10 + 1 + 20) / 3) and (f.minimum_purchase_gap, f.maximum_purchase_gap, f.last_purchase_gap) == (1, 20, 20)
    assert f.days_overdue == pytest.approx(9 - 31 / 3) and f.recency_to_gap_ratio == pytest.approx(9 / (31 / 3))
    assert f.channel_2_share == 0.75 and f.channel_2_spending_share == pytest.approx(0.9) and f.is_multi_channel == 1
    assert f.unique_products_purchased == 2 and f.repeat_article_rate == 0.5
    p = [0.75, 0.25] if sd.products()[0]["product_type_no"] != sd.products()[1]["product_type_no"] else [1.0]
    assert f.product_type_entropy == pytest.approx(-sum(x * math.log(x) for x in p))


def test_single_purchase_gives_missing_gaps_not_zero(tmp_path, settings, model):
    f = features(tmp_path, settings, model, sd.transactions(50) + [line("one", sd.AS_OF)]).loc["one"]
    assert f[["average_purchase_gap", "purchase_gap_cv", "days_overdue", "gap_acceleration", "purchase_price_cv"]].isna().all()
    assert f.recency_days == 0


def test_profile_encoding(tmp_path, settings, model):
    people = [dict(zip(sd.CU, v)) for v in (["00000001", "34", "1", "1.0", "active", "REGULARLY"], ["00000002", "150", "", "0", "LEFT CLUB", "Monthly"],
                                            ["00000003", "", "true", "False", "PRE-CREATE", "NONE"], ["00000004", "20", "", "", "Platinum", "Unknown"])]
    f = features(tmp_path, settings, model, sd.transactions(50), people)
    cols = ["customer_age", "customer_fn_flag", "customer_active_flag", "club_member_status_code", "fashion_news_frequency_code"]
    got = [[None if x != x else float(x) for x in f.loc[c, cols]] for c in ("00000001", "00000002", "00000003", "00000004", "00000005")]
    assert got == [[34, 1, 1, 2, 2], [None, 0, 0, 0, 1], [None, 1, 0, 1, 0], [20, 0, 0, None, None], [None] * 5]
    assert f.is_dominant_postal_code.isna().all()


def test_quantity_equals_repeated_lines(score):
    a = [line("q", sd.AS_OF, quantity=3)] + [{**r, "quantity": 1} for r in sd.transactions(50)]
    b = [line("q", sd.AS_OF, quantity=1)] * 3 + [{**r, "quantity": 1} for r in sd.transactions(50)]
    for rows in (a, b):
        for r in rows:
            r.pop("transaction_line_id", None)
    assert score(a)[1] == score(b)[1]


def test_repeated_line_id_counts_once_and_conflicts_fail(score):
    base = sd.transactions()
    summary, rows = score(base + base[:20])
    assert summary["counts"]["duplicate_transaction_rows"] == 20 and rows == score(base)[1]
    with pytest.raises(ChurnError) as e:
        score(base + [{**base[0], "price": "0.077"}])
    assert e.value.code == "CONFLICTING_LINE_ID"


def test_identical_lines_without_ids_are_kept(score):
    rows = [{k: v for k, v in r.items() if k != "transaction_line_id"} for r in sd.transactions()]
    assert score(rows + rows[:20])[0]["counts"]["units_in_window"] > score(rows)[0]["counts"]["units_in_window"]


def test_unusual_values_warn(score):
    tx = sd.transactions() + [line("", sd.AS_OF), line("no-profile", sd.AS_OF, channel=7), line("no-profile", sd.AS_OF, article="unknown-1"), line("no-profile", sd.AS_OF, price="0.7")]
    people = sd.customers(); people[0]["club_member_status"] = "GOLD"; people[1]["age"] = "7"
    goods = sd.products(); goods[0]["product_group_name"] = "Drones"
    summary, rows = score(tx, people, goods)
    assert {"ANONYMOUS_ROWS_EXCLUDED", "UNSEEN_SALES_CHANNEL", "UNKNOWN_ARTICLES", "PRICE_ABOVE_TRAINING_RANGE", "CUSTOMERS_WITHOUT_PROFILE",
            "UNSEEN_CATEGORY", "AGE_OUT_OF_RANGE", "UNSEEN_PRODUCT_GROUP"} <= codes(summary)
    assert "no-profile" in rows


@pytest.mark.parametrize("change, code", [
    ({"transaction_date": "22/09/2020"}, "INVALID_TRANSACTIONS"), ({"transaction_date": "2020-02-30"}, "INVALID_TRANSACTIONS"),
    ({"transaction_date": "2020-09-01T10:00:00Z"}, "INVALID_TRANSACTIONS"), ({"price": "-0.01"}, "INVALID_TRANSACTIONS"), ({"price": "nan"}, "INVALID_TRANSACTIONS"),
    ({"price": ""}, "INVALID_TRANSACTIONS"), ({"article_id": ""}, "INVALID_TRANSACTIONS"), ({"sales_channel_id": "web"}, "INVALID_TRANSACTIONS"),
    ({"quantity": "0"}, "INVALID_TRANSACTIONS"), ({"quantity": "-1"}, "INVALID_TRANSACTIONS"), ({"customer_id": "x" * 129}, "INVALID_TRANSACTIONS")])
def test_bad_transaction_rejects_the_run(score, change, code):
    rows = sd.transactions()
    rows[3] = {**rows[3], **change}
    with pytest.raises(ChurnError) as e:
        score(rows)
    assert e.value.code == code and sum(e.value.details["rows"].values()) == 1


@pytest.mark.parametrize("name, build, code", [
    ("transactions", lambda: sd.to_csv(sd.transactions())[:-9] + b"\n1,2\n", "MALFORMED_CSV"),
    ("transactions", lambda: sd.to_csv(sd.transactions(), gz=True)[:-50], "CORRUPT_FILE"),
    ("transactions", lambda: sd.to_csv(sd.transactions()) + "é".encode("latin-1"), "INVALID_ENCODING"),
    ("transactions", lambda: sd.to_csv(sd.transactions(), ["customer_id", "price"]), "MISSING_COLUMN"),
    ("transactions", lambda: b" \n", "EMPTY_FILE"), ("transactions", lambda: b",".join(c.encode() for c in sd.TX) + b"\n", "EMPTY_FILE"),
    ("customers", lambda: sd.to_csv(sd.customers() + sd.customers()[:1]), "DUPLICATE_CUSTOMER"),
    ("customers", lambda: sd.to_csv([{**sd.customers()[0], "customer_id": ""}]), "INVALID_CUSTOMERS"),
    ("customers", lambda: sd.to_csv([{**sd.customers()[0], "active": "yes please"}]), "INVALID_CUSTOMERS"),
    ("products", lambda: sd.to_csv(sd.products() + sd.products()[:1]), "DUPLICATE_PRODUCT"),
    ("products", lambda: sd.to_csv([{**sd.products()[0], "department_no": "Kids"}]), "INVALID_PRODUCTS"),
    ("products", lambda: sd.to_csv([{**p, "article_id": p["article_id"].lstrip("0")} for p in sd.products()]), "PRODUCTS_DO_NOT_MATCH")])
def test_bad_files_are_rejected(score, name, build, code):
    with pytest.raises(ChurnError) as e:
        score(**{name: build()})
    assert e.value.code == code
    assert "00000001" not in str(e.value.as_dict())  # no customer identifiers in errors


def test_history_and_freshness_rules(score):
    rows = sd.transactions()
    for kwargs, code in (({"start": sd.START + timedelta(1)}, "HISTORY_TOO_SHORT"), ({"as_of": sd.AS_OF + timedelta(15), "start": sd.START}, "DATA_STALE"),
                         ({"transactions": [line("a", date(2019, 1, 1))]}, "NO_ELIGIBLE_CUSTOMERS"),
                         ({"transactions": [{**r, "price": "19.99"} for r in rows]}, "PRICE_UNIT_MISMATCH")):
        with pytest.raises(ChurnError) as e:
            score(**kwargs)
        assert e.value.code == code
    assert "NEWEST_SALE_BEFORE_AS_OF" in codes(score(as_of=sd.AS_OF + timedelta(3))[0])
    holes = [r for r in rows if not "2020-05-01" <= r["transaction_date"] <= "2020-05-20"]
    assert next(w for w in score(holes)[0]["warnings"] if w["code"] == "HISTORY_GAP")["count"] >= 20


def test_bom_crlf_quotes_aliases_and_extra_columns(score):
    base = [{**r, "customer_id": f'{r["customer_id"]},"x" é'} for r in sd.transactions()]
    text = sd.to_csv(base).decode().replace("transaction_date", "t_dat", 1).replace("transaction_line_id", "Extra", 1)
    _, rows = score(transactions=b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode())
    assert '00000007,"x" é' in rows
