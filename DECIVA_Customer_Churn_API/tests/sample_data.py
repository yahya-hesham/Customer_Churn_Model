"""Invented exports. Writes examples/ when run directly:  python tests/sample_data.py"""
import csv
import gzip
import io
import random
from datetime import date, timedelta
from pathlib import Path

AS_OF, START = date(2020, 9, 22), date(2020, 3, 27)
TX = ["transaction_line_id", "customer_id", "transaction_date", "article_id", "price", "sales_channel_id", "quantity"]
CU = ["customer_id", "age", "fn", "active", "club_member_status", "fashion_news_frequency"]
PR = ["article_id", "product_type_no", "product_group_name", "graphical_appearance_no", "colour_group_code", "department_no", "index_group_no", "garment_group_no"]
GROUPS = ["Garment Upper body", "Garment Lower body", "Garment Full body", "Accessories", "Underwear", "Shoes"]


def products(n=40):
    r = random.Random(1)
    return [dict(zip(PR, [f"0{100000000 + i}", r.randint(1, 12), GROUPS[i % 6], 1010000 + r.randint(1, 9), r.randint(1, 20), r.randint(1000, 1020),
                          r.choice([1, 2, 3, 4, 26]), r.randint(1001, 1010)])) for i in range(n)]


def customers(n=60):
    r = random.Random(2)
    return [dict(zip(CU, [f"{i:08d}", r.choice(["", r.randint(18, 80)]), r.choice(["", "1"]), r.choice(["", "1"]),
                          r.choice(["ACTIVE", "ACTIVE", "PRE-CREATE", "Unknown"]), r.choice(["NONE", "Regularly", "Unknown"])])) for i in range(n)]


def transactions(n=60, start=START, end=AS_OF):
    """Customers 0..49 buy inside the window; 50..54 bought only before it; 55..59 never bought. Someone buys every day."""
    r, rows, days = random.Random(3), [], (end - start).days
    articles = [p["article_id"] for p in products()]

    def add(customer, day):
        rows.append(dict(zip(TX, [f"L{len(rows):06d}", f"{customer:08d}", day.isoformat(), r.choice(articles), f"{r.uniform(0.005, 0.09):.6f}", r.choice([1, 2, 2]), r.choice([1, 1, 1, 2])])))
    for i in range(days + 1):
        add(r.randrange(min(n, 50)), start + timedelta(i))
    for customer in range(min(n, 50)):
        for _ in range(r.randint(1, 8)):
            add(customer, start + timedelta(r.randint(0, days)))
    for customer in range(50, min(n, 55)):
        add(customer, start - timedelta(20))
    return rows


def to_csv(rows, columns=None, gz=False) -> bytes:
    out = io.StringIO(newline="")
    w = csv.DictWriter(out, columns or list(rows[0]), lineterminator="\n", extrasaction="ignore")
    w.writeheader(); w.writerows(rows)
    data = out.getvalue().encode()
    return gzip.compress(data, mtime=0) if gz else data


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[1] / "examples"
    for name, rows in (("transactions", transactions()), ("customers", customers()), ("products", products())):
        (folder / f"sample_{name}.csv").write_bytes(to_csv(rows))
