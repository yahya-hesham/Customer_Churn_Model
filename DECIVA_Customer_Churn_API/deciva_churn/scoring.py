"""Business exports in, predictions.csv out. No Flask here: call score_exports() from anywhere."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from .contract import EXCLUSION_COLUMNS, HORIZON_DAYS, PREDICTION_COLUMNS
from .features import build_feature_query
from .ingest import stage
from .model import ChurnModel, sha256


def connect(work_dir: Path, settings) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(work_dir / "work.duckdb"))
    con.execute(f"SET memory_limit='{settings.memory_limit}'")
    con.execute(f"SET threads={int(settings.threads)}")
    con.execute(f"SET temp_directory='{(work_dir / 'spill').as_posix()}'")
    con.execute("SET enable_progress_bar=false")
    return con


def feature_batches(con, as_of: date, spec: dict, rows: int):
    result = con.execute(build_feature_query(con, as_of, spec))
    while len(frame := result.fetch_df_chunk(max(1, rows // 2048))):
        yield frame


def score_exports(files: dict[str, Path], as_of: date, history_start: date, model: ChurnModel, settings, work_dir: Path,
                  out_dir: Path, organization_id: str, run_id: str) -> dict:
    """Write predictions.csv and exclusions.csv to out_dir. They appear only when the whole run is valid."""
    con = connect(work_dir, settings)
    try:
        counts, warnings = stage(con, files, as_of, history_start, settings, model.product_groups)
        partial = work_dir / "predictions.partial"
        scored, tiers = 0, {"High": 0, "Medium": 0, "Low": 0}
        previous = None
        with partial.open("w", encoding="utf8", newline="") as f:
            f.write(",".join(PREDICTION_COLUMNS) + "\n")
            for frame in feature_batches(con, as_of, model.product_spec, settings.batch_rows):
                p = model.score(frame)
                if not np.isfinite(p).all() or (p < 0).any() or (p > 1).any():
                    raise RuntimeError("The model returned a score outside 0 to 1.")
                ids = frame["customer_id"]
                if ids.duplicated().any() or (previous is not None and ids.iloc[0] == previous):
                    raise RuntimeError("A customer was scored twice.")  # rows arrive sorted by customer_id
                previous = ids.iloc[-1]
                tier = model.tiers(p)
                for k, n in zip(*np.unique(tier, return_counts=True)):
                    tiers[str(k)] += int(n)
                pd.DataFrame({"organization_id": organization_id, "run_id": run_id, "customer_id": ids, "as_of_date": str(as_of),
                              "horizon_days": HORIZON_DAYS, "churn_probability": np.char.mod("%.8f", p), "predicted_churn": (p >= model.high).astype(int),
                              "risk_tier": tier, "model_version": model.version, "threshold_version": model.threshold_version},
                             columns=list(PREDICTION_COLUMNS)).to_csv(f, header=False, index=False, lineterminator="\n")
                scored += len(frame)
        if scored != counts["customers_eligible"]:
            raise RuntimeError(f"{scored} customers scored, {counts['customers_eligible']} expected.")
        exclusions = work_dir / "exclusions.partial"
        con.execute(f"COPY (SELECT {', '.join(EXCLUSION_COLUMNS)} FROM exclusions ORDER BY customer_id) TO '{exclusions.as_posix()}' (HEADER, DELIMITER ',')")
    finally:
        con.close()
    out_dir.mkdir(parents=True, exist_ok=True)
    os.replace(exclusions, out_dir / "exclusions.csv")
    os.replace(partial, out_dir / "predictions.csv")
    counts.update(customers_scored=scored, predicted_churn=tiers["High"], by_risk_tier=tiers)
    return {"counts": counts, "warnings": warnings, "predictions": {"row_count": scored, "sha256": sha256(out_dir / "predictions.csv")}}
