"""Runs the ORIGINAL notebook loader and feature builder, unchanged, without its training cells.

Only configuration constants, function definitions and the product-spec lines are taken from
Customer_Churn_Prediction_XGB_V3.ipynb. Cells that fit, tune, calibrate or export are never executed,
and the GPU probe in the configuration cell (which fits a one-tree model) is skipped.
"""
from __future__ import annotations

import ast
import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK = ROOT / "Customer_Churn_Prediction_XGB_V3.ipynb"
CONFIG_CELL, LOADER_CELL, SPEC_CELL, SPLIT_CELL, FEATURE_CELL = 4, 6, 9, 11, 13
SKIPPED_NAMES = {"XGB_DEVICE", "detect_device"}


def _definitions(source: str, extra: tuple[str, ...] = ()) -> ast.Module:
    keep = []
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.Import, ast.ImportFrom)):
            if getattr(node, "name", None) not in SKIPPED_NAMES:
                keep.append(node)
        elif isinstance(node, ast.Assign):
            names = {t.id for t in node.targets if isinstance(t, ast.Name)}
            if not names & SKIPPED_NAMES:
                keep.append(node)
    return ast.Module(body=keep, type_ignores=[])


def load(transactions: Path | None, cache: Path, memory: str = "6GB", threads: int = 6) -> dict:
    """Return the notebook namespace with an open connection `con` and `first`, `last`, `quality`.

    With transactions=None the tables cached by an earlier load are opened read-only, so several
    checks can run at once.
    """
    import gc, os, subprocess, sys, time
    from contextlib import contextmanager

    import duckdb
    import numpy as np
    import pandas as pd

    cells = ["".join(c["source"]) for c in json.loads(NOTEBOOK.read_text(encoding="utf8"))["cells"]]
    ns: dict = dict(contextmanager=contextmanager, timedelta=timedelta, Path=Path, gc=gc, json=json, os=os,
                    subprocess=subprocess, sys=sys, time=time, duckdb=duckdb, np=np, pd=pd)

    def run(cell):
        exec(compile(_definitions(cells[cell]), f"notebook-cell-{cell}", "exec"), ns)

    run(CONFIG_CELL)
    ns.update(TRANSACTIONS_PATH=str(transactions), ARTICLES_PATH=str(ROOT / "data/articles_cleaned.csv"),
              CUSTOMERS_PATH=str(ROOT / "data/customers_cleaned.csv"), CUSTOMER_FEATURES_PATH="",
              OUTPUT_DIR=cache, DUCKDB_MEMORY=memory, THREADS=threads)
    run(LOADER_CELL)
    if transactions is None:
        con = ns["con"] = duckdb.connect(str(cache / "_working_v3.duckdb"), read_only=True)
        con.execute(f"SET memory_limit='{memory}'")
        con.execute(f"SET threads={threads}")
        ns["quality"] = json.loads(con.execute("SELECT quality FROM _tx_meta").fetchone()[0])
        ns["first"], ns["last"] = (date.fromisoformat(ns["quality"][k]) for k in ("first_date", "last_date"))
    else:
        ns["con"] = ns["connect"](cache)
        ns["con"].execute("SET enable_progress_bar=false")
        ns["first"], ns["last"], ns["quality"] = ns["load_transactions"](ns["con"], inspect_files=False)
    # The specification cell assigns names from `quality` and `con`, both present now.
    run(SPEC_CELL)
    run(FEATURE_CELL)
    exec(compile(ast.Module(body=[n for n in ast.parse(cells[SPLIT_CELL]).body if isinstance(n, ast.FunctionDef)],
                            type_ignores=[]), "notebook-cell-split", "exec"), ns)
    return ns


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--transactions", type=Path, default=ROOT / "data/transactions_cleaned.csv")
    p.add_argument("--cache", type=Path, required=True)
    a = p.parse_args()
    n = load(a.transactions, a.cache)
    print(n["first"], n["last"], len(n["FEATURES"]), n["PRODUCT_SPEC"])
    print(n["con"].execute("SELECT * FROM pg_map ORDER BY pg").fetchall())
    print(n["con"].execute("SELECT COUNT(*), COUNT(is_dominant_postal_code), COUNT(customer_fn_flag), SUM(customer_fn_flag), SUM(customer_active_flag) FROM cust_profile").fetchall())
