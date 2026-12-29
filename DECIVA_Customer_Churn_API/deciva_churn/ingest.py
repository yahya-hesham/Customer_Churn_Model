"""Reads the three exports, validates them and stages typed, cut-off tables in DuckDB.

Only rows with transaction_date <= as_of reach the tables used for features. Nothing here fits anything.
"""
from __future__ import annotations

import codecs
import csv
import gzip
import io
import re
import zlib
from datetime import date, timedelta
from pathlib import Path

import duckdb

from . import contract as c
from .errors import ChurnError

CHUNK = 4 * 1024 * 1024


def _open(path: Path):
    with path.open("rb") as f:
        packed = f.read(2) == b"\x1f\x8b"
    return (gzip.open(path, "rb") if packed else path.open("rb")), packed


def check_file(path: Path, name: str, max_bytes: int) -> tuple[list[str], bool]:
    """Bounded-memory integrity check: gzip checksum, size after unpacking, UTF-8. Returns header and gzip flag."""
    stream, packed = _open(path)
    decoder, total, head = codecs.getincrementaldecoder("utf-8-sig")(), 0, ""
    try:
        with stream:
            while chunk := stream.read(CHUNK):
                total += len(chunk)
                if total > max_bytes:
                    raise ChurnError("FILE_TOO_LARGE", f"The {name} file is larger than {max_bytes // 1024 ** 2} MB after unpacking.", 413)
                if b"\x00" in chunk:
                    raise ChurnError("INVALID_ENCODING", f"The {name} file contains NUL bytes. Send UTF-8 CSV.")
                text = decoder.decode(chunk)
                if len(head) < 65536:
                    head += text[:65536]
            decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        raise ChurnError("INVALID_ENCODING", f"The {name} file is not valid UTF-8.") from None
    except (EOFError, gzip.BadGzipFile, zlib.error):
        raise ChurnError("CORRUPT_FILE", f"The {name} gzip file is damaged or incomplete.") from None
    if not head.strip():
        raise ChurnError("EMPTY_FILE", f"The {name} file is empty.")
    return [h.strip() for h in next(csv.reader(io.StringIO(head)))], packed


def _lit(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _source(path: Path, name: str, max_bytes: int, warnings: list) -> str:
    header, packed = check_file(path, name, max_bytes)
    lowered = [h.lower() for h in header]
    if len(set(lowered)) != len(lowered):
        raise ChurnError("DUPLICATE_COLUMN", f"The {name} header repeats a column name.", details={"header": header[:60]})
    picked, missing = {}, []
    for canonical, aliases in {**c.REQUIRED[name], **c.OPTIONAL[name]}.items():
        found = [a for a in aliases if a in lowered]
        if found:
            picked[canonical] = f"c{lowered.index(found[0])}"
        elif canonical in c.REQUIRED[name]:
            missing.append(canonical)
    if missing:
        raise ChurnError("MISSING_COLUMN", f"The {name} file has no column {', '.join(missing)}.", details={"file": name, "missing": missing})
    columns = "{" + ", ".join(f"'c{i}': 'VARCHAR'" for i in range(len(header))) + "}"
    select = ", ".join(f"NULLIF(TRIM({picked[k]}), '') AS {k}" if k in picked else f"CAST(NULL AS VARCHAR) AS {k}"
                       for k in {**c.REQUIRED[name], **c.OPTIONAL[name]})
    return (f"SELECT {select} FROM read_csv({_lit(path.as_posix())}, auto_detect=false, header=true, delim=',', quote='\"', "
            f"escape='\"', columns={columns}, compression='{'gzip' if packed else 'none'}')")


def _create(con, table: str, select: str, name: str) -> None:
    try:
        con.execute(f"CREATE TABLE {table} AS {select}")
    except duckdb.OutOfMemoryException:
        raise
    except (duckdb.InvalidInputException, duckdb.ConversionException, duckdb.IOException) as e:
        line = re.search(r"[Ll]ine:?\s*(\d+)", str(e))  # the original text quotes customer rows, so it is not passed on
        raise ChurnError("MALFORMED_CSV", f"The {name} file has a row that does not match its header.",
                         details={"file": name, "line": int(line[1]) if line else None}) from None


def _reject(con, code: str, name: str, table: str, checks: dict[str, tuple[str, str]]) -> None:
    """checks: problem -> (condition, column whose offending values may be shown)."""
    row = con.execute("SELECT " + ", ".join(f"COUNT(*) FILTER (WHERE {cond})" for cond, _ in checks.values()) + f" FROM {table}").fetchone()
    bad = {k: n for k, n in zip(checks, row) if n}
    if bad:
        examples = {k: [str(v[0])[:40] for v in con.execute(f"SELECT DISTINCT {checks[k][1]} FROM {table} WHERE {checks[k][0]} LIMIT 3").fetchall()]
                    for k in bad if checks[k][1] != "NULL"}
        raise ChurnError(code, f"The {name} file has invalid rows. Correct the export; nothing was scored.", details={"rows": bad, "examples": examples})


def stage(con, files: dict[str, Path], as_of: date, history_start: date, settings, product_groups: dict[str, int]) -> tuple[dict, list]:
    """Create tx (180-day window only), cust, cust_profile and population. Returns counts and warnings."""
    warnings: list[dict] = []

    def warn(code, message, count=None):
        warnings.append({"code": code, "message": message, "count": count})

    limit = settings.max_unpacked_mb * 1024 ** 2
    window_start = as_of - timedelta(days=c.LOOKBACK_DAYS - 1)
    if history_start > window_start:
        raise ChurnError("HISTORY_TOO_SHORT", f"history_start must be {window_start} or earlier for this as_of_date (180 days including it).",
                         details={"required_history_start": str(window_start)})
    end, start = f"DATE '{as_of}'", f"DATE '{window_start}'"

    # ---- transactions
    _create(con, "raw_tx", f"""SELECT customer_id, transaction_date, article_id, price, sales_channel_id, transaction_line_id, quantity,
            CASE WHEN regexp_full_match(transaction_date, '\\d{{4}}-\\d{{2}}-\\d{{2}}') THEN TRY_CAST(transaction_date AS DATE) END AS d,
            TRY_CAST(price AS FLOAT) AS p, TRY_CAST(sales_channel_id AS TINYINT) AS ch,
            CASE WHEN quantity IS NULL THEN 1 ELSE TRY_CAST(quantity AS INTEGER) END AS q
            FROM ({_source(files['transactions'], 'transactions', limit, warnings)})""", "transactions")
    received = con.execute("SELECT COUNT(*) FROM raw_tx").fetchone()[0]
    if not received:
        raise ChurnError("EMPTY_FILE", "The transactions file has a header but no rows.")
    _reject(con, "INVALID_TRANSACTIONS", "transactions", "raw_tx", {
        "invalid_date": ("d IS NULL", "transaction_date"),
        "invalid_price": ("p IS NULL OR NOT isfinite(p) OR p < 0", "price"),
        "missing_article_id": ("article_id IS NULL", "NULL"),
        "invalid_sales_channel_id": ("ch IS NULL", "sales_channel_id"),
        "invalid_quantity": (f"q IS NULL OR q < 1 OR q > {c.MAX_QUANTITY}", "quantity"),
        "customer_id_too_long": ("length(customer_id) > 128", "NULL"),
    })
    anonymous, future, before = con.execute(f"""SELECT COUNT(*) FILTER (WHERE customer_id IS NULL), COUNT(*) FILTER (WHERE d > {end}),
        COUNT(*) FILTER (WHERE d < {start}) FROM raw_tx""").fetchone()
    if anonymous:
        warn("ANONYMOUS_ROWS_EXCLUDED", "Transactions without a customer_id were left out.", anonymous)
    if future:
        warn("FUTURE_ROWS_IGNORED", "Transactions after as_of_date were removed before any calculation.", future)

    # The cut-off and the line-id deduplication come first. Everything below reads only `known`.
    con.execute(f"CREATE TABLE known AS SELECT * EXCLUDE (transaction_date, price, sales_channel_id, quantity) FROM raw_tx WHERE d <= {end} AND customer_id IS NOT NULL")
    with_id, distinct_rows, distinct_ids = con.execute("""SELECT COUNT(transaction_line_id),
        COUNT(DISTINCT (transaction_line_id, customer_id, d, article_id, p, ch, q)) FILTER (WHERE transaction_line_id IS NOT NULL),
        COUNT(DISTINCT transaction_line_id) FROM known""").fetchone() if con.execute(
        "SELECT EXISTS (SELECT 1 FROM known WHERE transaction_line_id IS NOT NULL)").fetchone()[0] else (0, 0, 0)
    if distinct_rows != distinct_ids:
        raise ChurnError("CONFLICTING_LINE_ID", "The same transaction_line_id appears with different contents.",
                         details={"conflicting_ids": distinct_rows - distinct_ids})
    duplicates = with_id - distinct_ids
    if duplicates:
        con.execute("""CREATE OR REPLACE TABLE known AS SELECT * FROM known WHERE transaction_line_id IS NULL
            UNION ALL SELECT DISTINCT * FROM known WHERE transaction_line_id IS NOT NULL""")
        warn("DUPLICATE_LINES_REMOVED", "Repeated transaction_line_id rows were counted once.", duplicates)
    con.execute("DROP TABLE raw_tx")

    newest, in_window, median_price, above_max, odd_channel = con.execute(f"""SELECT MAX(d), COUNT(*) FILTER (WHERE d >= {start}),
        MEDIAN(p) FILTER (WHERE d >= {start}), COUNT(*) FILTER (WHERE d >= {start} AND p > {c.TRAINING_MAX_PRICE * 1.0001}),
        COUNT(*) FILTER (WHERE d >= {start} AND ch NOT IN (1, 2)) FROM known""").fetchone()
    if not in_window:
        raise ChurnError("NO_ELIGIBLE_CUSTOMERS", f"No identified customer has a purchase from {window_start} to {as_of}.")
    behind = (as_of - newest).days
    if behind > settings.max_stale_days:
        raise ChurnError("DATA_STALE", f"The newest sale is {behind} days before as_of_date. Customers would look inactive because data is missing.",
                         details={"newest_transaction": str(newest), "max_stale_days": settings.max_stale_days})
    if behind:
        warn("NEWEST_SALE_BEFORE_AS_OF", f"The newest sale is dated {newest}. Check that the export contains the whole as_of_date.", behind)
    if median_price > c.TRAINING_MAX_PRICE:
        raise ChurnError("PRICE_UNIT_MISMATCH", "Prices are not in the unit the model was trained on (H&M scaled price, at most 0.592). "
                         "The scores would be meaningless.", details={"median_price": round(median_price, 4), "training_max_price": round(c.TRAINING_MAX_PRICE, 4)})
    if above_max:
        warn("PRICE_ABOVE_TRAINING_RANGE", "Some prices are higher than any price seen in training.", above_max)
    if odd_channel:
        warn("UNSEEN_SALES_CHANNEL", "Channels other than 1 (store) and 2 (online) were not seen in training.", odd_channel)
    gap = con.execute(f"""SELECT MAX(g) FROM (SELECT date_diff('day', LAG(d, 1, {start} - 1) OVER (ORDER BY d), d) - 1 AS g
        FROM (SELECT DISTINCT d FROM known WHERE d >= {start}))""").fetchone()[0]
    if gap >= 7:
        warn("HISTORY_GAP", "The longest period without any sale inside the 180 days, in days. Check for missing imports.", int(gap))

    # ---- products
    ints = ("product_type_no", "graphical_appearance_no", "colour_group_code", "department_no", "index_group_no", "garment_group_no")
    _create(con, "products", _source(files["products"], "products", limit, warnings), "products")
    _reject(con, "INVALID_PRODUCTS", "products", "products", {
        "missing_article_id": ("article_id IS NULL", "NULL"),
        **{f"invalid_{k}": (f"{k} IS NOT NULL AND TRY_CAST({k} AS INTEGER) IS NULL", k) for k in ints}})
    repeated = con.execute("SELECT COUNT(*) - COUNT(DISTINCT article_id) FROM products").fetchone()[0]
    if repeated:
        raise ChurnError("DUPLICATE_PRODUCT", "The products file repeats an article_id.", details={"repeated_rows": repeated})
    con.execute("CREATE TABLE pg_map (pgn VARCHAR, pg INTEGER)")
    con.executemany("INSERT INTO pg_map VALUES (?, ?)", list(product_groups.items()))

    # ---- customers
    _create(con, "customers", _source(files["customers"], "customers", limit, warnings), "customers")
    flag = "({0} IS NOT NULL AND lower({0}) NOT IN ('1', '0', '1.0', '0.0', 'true', 'false'))"
    _reject(con, "INVALID_CUSTOMERS", "customers", "customers", {
        "missing_customer_id": ("customer_id IS NULL", "NULL"),
        "customer_id_too_long": ("length(customer_id) > 128", "NULL"),
        "invalid_age": ("age IS NOT NULL AND TRY_CAST(age AS FLOAT) IS NULL", "age"),
        "invalid_fn": (flag.format("fn"), "fn"), "invalid_active": (flag.format("active"), "active")})
    submitted, unique = con.execute("SELECT COUNT(*), COUNT(DISTINCT customer_id) FROM customers").fetchone()
    if submitted != unique:
        raise ChurnError("DUPLICATE_CUSTOMER", "The customers file repeats a customer_id.", details={"repeated_rows": submitted - unique})
    for column, codes in (("club_member_status", c.CLUB_CODES), ("fashion_news_frequency", c.NEWS_CODES)):
        known_values = ", ".join(_lit(k) for k in (*codes, *c.UNKNOWN_CATEGORIES))
        unseen = con.execute(f"SELECT COUNT(*) FROM customers WHERE upper({column}) NOT IN ({known_values})").fetchone()[0]
        if unseen:
            warn("UNSEEN_CATEGORY", f"Unknown {column} values were treated as missing.", unseen)
    odd_age = con.execute("SELECT COUNT(*) FROM customers WHERE CAST(age AS FLOAT) NOT BETWEEN 10 AND 100").fetchone()[0]
    if odd_age:
        warn("AGE_OUT_OF_RANGE", "Ages outside 10 to 100 were treated as missing.", odd_age)

    # ---- integer keys and the window table the feature SQL reads
    con.execute(f"""CREATE TABLE population AS SELECT customer_id, k.last_d, k.in_window, cu.customer_id IS NOT NULL AS has_profile
        FROM (SELECT customer_id, MAX(d) AS last_d, COUNT(*) FILTER (WHERE d >= {start}) > 0 AS in_window FROM known GROUP BY customer_id) k
        FULL JOIN (SELECT customer_id FROM customers) cu USING (customer_id)""")
    con.execute("CREATE TABLE cust AS SELECT customer_id, CAST(row_number() OVER (ORDER BY customer_id) AS INTEGER) AS cid FROM population WHERE in_window")
    expand = ", range(q)" if con.execute(f"SELECT MAX(q) FROM known WHERE d >= {start}").fetchone()[0] > 1 else ""
    con.execute(f"""CREATE TABLE tx AS WITH art AS (
            SELECT article_id, CAST(row_number() OVER (ORDER BY article_id) AS INTEGER) AS aid FROM (SELECT DISTINCT article_id FROM known WHERE d >= {start})),
        attr AS (SELECT article_id, {', '.join(f'CAST({k} AS INTEGER) AS {k}' for k in ints)}, product_group_name FROM products)
        SELECT cu.cid, s.d AS purchase_date, a.aid, s.p AS price, s.ch, x.product_type_no AS pt, x.department_no AS dp, x.colour_group_code AS cl,
               x.garment_group_no AS gg, x.index_group_no AS ig, x.graphical_appearance_no AS ga, m.pg, x.article_id IS NOT NULL AS matched, x.product_group_name AS pgn
        FROM known s JOIN cust cu USING (customer_id) JOIN art a USING (article_id) LEFT JOIN attr x USING (article_id)
        LEFT JOIN pg_map m ON x.product_group_name = m.pgn{expand}
        WHERE s.d >= {start} ORDER BY s.d""")
    units, matched, unseen_group = con.execute("SELECT COUNT(*), COUNT(*) FILTER (WHERE matched), COUNT(*) FILTER (WHERE pgn IS NOT NULL AND pg IS NULL) FROM tx").fetchone()
    if matched / units < c.MIN_PRODUCT_COVERAGE:
        raise ChurnError("PRODUCTS_DO_NOT_MATCH", "Fewer than half of the sold units have a row in the products file. Check for lost leading zeros in article_id.",
                         details={"coverage": round(matched / units, 4)})
    if matched < units:
        warn("UNKNOWN_ARTICLES", "Sold units without a row in the products file. Their product attributes are missing.", units - matched)
    if unseen_group:
        warn("UNSEEN_PRODUCT_GROUP", "Units with a product_group_name that does not exist in the model's list.", unseen_group)

    def code(column, codes):
        return f"CASE upper({column}) " + " ".join(f"WHEN {_lit(k)} THEN {v}" for k, v in codes.items()) + " END"

    truthy = "CASE WHEN lower({0}) IN ('1', '1.0', 'true') THEN 1.0 ELSE 0.0 END"
    con.execute(f"""CREATE TABLE cust_profile AS SELECT c.cid,
            CASE WHEN CAST(cu.age AS FLOAT) BETWEEN 10 AND 100 THEN CAST(cu.age AS FLOAT) END AS customer_age,
            CASE WHEN cu.customer_id IS NOT NULL THEN {truthy.format('cu.fn')} END AS customer_fn_flag,
            CASE WHEN cu.customer_id IS NOT NULL THEN {truthy.format('cu.active')} END AS customer_active_flag,
            {code('cu.club_member_status', c.CLUB_CODES)} AS club_member_status_code,
            {code('cu.fashion_news_frequency', c.NEWS_CODES)} AS fashion_news_frequency_code,
            CAST(NULL AS FLOAT) AS is_dominant_postal_code  -- always missing in training, see FEATURE_SPECIFICATION.md
        FROM cust c LEFT JOIN customers cu USING (customer_id)""")
    con.execute("""CREATE TABLE exclusions AS SELECT customer_id, CASE WHEN last_d IS NULL THEN 'NO_PURCHASE_ON_OR_BEFORE_AS_OF'
        ELSE 'NO_PURCHASE_IN_LAST_180_DAYS' END AS reason FROM population WHERE in_window IS NOT TRUE""")
    total, eligible, no_profile = con.execute("SELECT COUNT(*), COUNT(*) FILTER (WHERE in_window), COUNT(*) FILTER (WHERE in_window AND NOT has_profile) FROM population").fetchone()
    if no_profile:
        warn("CUSTOMERS_WITHOUT_PROFILE", "Eligible customers that are missing from the customers file. Scored with missing profile fields.", no_profile)
    if str(as_of) < c.MODEL_TRAINED_THROUGH:
        warn("AS_OF_INSIDE_TRAINING_PERIOD", "The model learned from outcomes after this date. Do not measure accuracy on this run.")
    if str(as_of) > c.HISTORY_VALIDATED_THROUGH:
        warn("AS_OF_AFTER_VALIDATED_PERIOD", "The model has never been checked on data this recent.")
    reasons = dict(con.execute("SELECT reason, COUNT(*) FROM exclusions GROUP BY reason ORDER BY reason").fetchall())
    counts = {"transaction_rows_received": received, "transaction_rows_after_as_of": future, "transaction_rows_without_customer": anonymous,
              "duplicate_transaction_rows": duplicates, "units_in_window": units, "customer_rows_received": submitted, "customers_known": total,
              "customers_eligible": eligible, "customers_excluded": total - eligible, "excluded_by_reason": reasons}
    con.execute("DROP TABLE known")
    return counts, warnings
