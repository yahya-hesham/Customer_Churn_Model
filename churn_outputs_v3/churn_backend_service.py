"""
================================================================================
H&M Customer Churn Prediction — Production Backend Inference & REST API Service
================================================================================
Generated Automatically by Customer_Churn_Prediction_XGB_V3.ipynb
Model Artifact : churn_model.joblib (XGBoost + Platt Logistic Calibration)
Batch Scores   : customer_churn_predictions.csv (Pre-scored active customers)
Model Version  : churn_v3_xgb_full (80 Point-in-Time Features)
Horizon / Look : 90-day Churn Horizon | 180-day Lookback Window

Quick Start for Backend Engineers:
----------------------------------
1. Install runtime dependencies:
   pip install fastapi uvicorn joblib numpy pandas scikit-learn "xgboost>=2.0" pydantic

2. Configure paths (defaults to same directory as this script):
   export CHURN_MODEL_PATH="churn_model.joblib"
   export CHURN_PREDICTIONS_PATH="customer_churn_predictions.csv"

3. Launch REST API server (Interactive Swagger UI at http://localhost:8000/docs):
   uvicorn churn_backend_service:app --host 0.0.0.0 --port 8000

4. Or import directly inside Django / Flask / Celery workers:
   from churn_backend_service import ChurnInferenceEngine
   engine = ChurnInferenceEngine("churn_model.joblib", "customer_churn_predictions.csv")
   result = engine.predict_one(customer_features_dict)
================================================================================
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import joblib
import numpy as np
import pandas as pd

try:
    from fastapi import FastAPI, HTTPException
    from pydantic import BaseModel, Field

    FASTAPI_AVAILABLE = True
except ImportError:
    FASTAPI_AVAILABLE = False

DEFAULT_DIR = Path(__file__).resolve().parent

EXPECTED_FEATURES: List[str] = [
    "recency_days",
    "purchase_frequency",
    "monetary_value",
    "average_purchase_price",
    "unique_products_purchased",
    "active_purchase_days",
    "observed_tenure_days",
    "average_records_per_active_day",
    "product_diversity_ratio",
    "average_purchase_gap",
    "purchase_gap_cv",
    "purchases_last_30_days",
    "purchases_last_60_days",
    "purchases_last_90_days",
    "spending_last_30_days",
    "spending_last_90_days",
    "recent_purchase_share",
    "weekend_purchase_share",
    "purchases_last_7_days",
    "spending_last_7_days",
    "previous_30_day_purchases",
    "purchase_change_30_days",
    "active_days_last_30_days",
    "active_days_last_90_days",
    "minimum_purchase_gap",
    "maximum_purchase_gap",
    "recency_to_gap_ratio",
    "days_overdue",
    "channel_2_share",
    "channel_2_spending_share",
    "is_multi_channel",
    "maximum_purchase_price",
    "purchase_price_cv",
    "average_relative_price",
    "relative_price_std",
    "customer_age",
    "n_product_types",
    "n_departments",
    "n_colour_groups",
    "n_product_groups",
    "n_garment_groups",
    "n_index_groups",
    "n_graphical_appearances",
    "product_type_diversity_ratio",
    "department_diversity_ratio",
    "colour_group_diversity_ratio",
    "product_types_last_90_days",
    "departments_last_90_days",
    "product_type_top_share",
    "product_type_entropy",
    "department_top_share",
    "department_entropy",
    "colour_group_top_share",
    "colour_group_entropy",
    "garment_group_top_share",
    "garment_group_entropy",
    "index_group_1_share",
    "index_group_2_share",
    "index_group_3_share",
    "index_group_26_share",
    "index_group_4_share",
    "product_group_8_share",
    "product_group_7_share",
    "product_group_6_share",
    "product_group_17_share",
    "product_group_16_share",
    "product_group_1_share",
    "last_purchase_gap",
    "gap_acceleration",
    "spending_momentum_30_90",
    "purchase_momentum_30_90",
    "active_days_momentum_30_90",
    "avg_spend_per_active_day",
    "repeat_article_rate",
    "repeat_department_rate",
    "customer_fn_flag",
    "customer_active_flag",
    "club_member_status_code",
    "fashion_news_frequency_code",
    "is_dominant_postal_code"
]

OFFLINE_BENCHMARKS: Dict[str, Any] = {
    "model_version": "churn_v3_xgb_full",
    "model_name": "XGB_V3_All_Features",
    "model_variant": "{\"colsample_bytree\": 0.55, \"learning_rate\": 0.03, \"max_depth\": 6, \"min_child_weight\": 30}",
    "test_snapshot": "2020-06-24",
    "test_rows": 150000,
    "roc_auc": 0.770588,
    "average_precision": 0.737606,
    "lift_at_10pct": 1.710243,
    "brier_score": 0.19579,
    "f2_threshold": 0.16496,
    "medium_threshold": 0.08248,
    "balanced_threshold": 0.5
}


class ChurnInferenceEngine:
    """
    Production inference engine for `churn_model.joblib` and batch lookup table.
    Applies exact training-time preprocessing:
      1. Enforces exact feature column order (`bundle["features"]`)
      2. Casts values to `float32` and maps `+/-inf` -> `NaN`
      3. Computes raw XGBoost probability
      4. Applies Platt logistic calibration (`logit(p)` -> `LogisticRegression.predict_proba`)
      5. Assigns risk tiers (`High`, `Medium`, `Low`) and CRM action recommendations
    """

    def __init__(
        self,
        model_path: Union[str, Path] = DEFAULT_DIR / "churn_model.joblib",
        predictions_csv_path: Optional[Union[str, Path]] = DEFAULT_DIR / "customer_churn_predictions.csv",
        preload_lookup: bool = True,
    ) -> None:
        self.model_path = Path(model_path)
        self.predictions_csv_path = Path(predictions_csv_path) if predictions_csv_path else None
        self.bundle: Optional[Dict[str, Any]] = None
        self.lookup_index: Dict[str, Dict[str, Any]] = {}

        if self.model_path.is_file():
            self.load_model(self.model_path)

        if preload_lookup and self.predictions_csv_path and self.predictions_csv_path.is_file():
            self.load_predictions_lookup(self.predictions_csv_path)

    def load_model(self, model_path: Union[str, Path]) -> None:
        self.bundle = joblib.load(model_path)
        required = {"model", "features", "high_threshold", "medium_threshold"}
        missing = required - set(self.bundle.keys())
        if missing:
            raise ValueError(f"Invalid model bundle; missing keys: {sorted(missing)}")

    def load_predictions_lookup(self, csv_path: Union[str, Path]) -> int:
        df = pd.read_csv(
            csv_path,
            dtype={
                "customer_id": str,
                "snapshot_date": str,
                "churn_probability": float,
                "risk_tier": str,
            },
        )
        high_th = self.high_threshold
        med_th = self.medium_threshold
        self.lookup_index = {
            row.customer_id: {
                "customer_id": row.customer_id,
                "snapshot_date": row.snapshot_date,
                "churn_probability": round(float(row.churn_probability), 6),
                "risk_tier": row.risk_tier,
                "recommended_action": self._recommend_action(float(row.churn_probability), high_th, med_th),
            }
            for row in df.itertuples(index=False)
        }
        return len(self.lookup_index)

    @property
    def features(self) -> List[str]:
        return list(self.bundle["features"]) if self.bundle else list(EXPECTED_FEATURES)

    @property
    def high_threshold(self) -> float:
        return float(self.bundle["high_threshold"]) if self.bundle else float(OFFLINE_BENCHMARKS["f2_threshold"])

    @property
    def medium_threshold(self) -> float:
        return float(self.bundle["medium_threshold"]) if self.bundle else float(OFFLINE_BENCHMARKS["medium_threshold"])

    @staticmethod
    def _logit(p: np.ndarray) -> np.ndarray:
        clipped = np.clip(np.asarray(p, dtype=np.float64), 1e-6, 1.0 - 1e-6)
        return np.log(clipped / (1.0 - clipped)).reshape(-1, 1)

    @staticmethod
    def _recommend_action(prob: float, high_th: float, med_th: float) -> Dict[str, str]:
        if prob >= 0.72:
            return {
                "tier": "Critical (Top 10% Decile)",
                "campaign_channel": "VIP Voucher / Direct Discount + Push",
                "action_code": "RETENTION_VOUCHER_HIGH",
                "notes": "Highest churn concentration; prioritize high-value retention incentive.",
            }
        if prob >= 0.50:
            return {
                "tier": "High (Balanced Cutoff >= 0.50)",
                "campaign_channel": "Targeted Personalized Offer + Email",
                "action_code": "TARGETED_OFFER_MED",
                "notes": "Strong churn probability; suitable for moderate targeted offers.",
            }
        if prob >= high_th:
            return {
                "tier": "Elevated (F2 High-Recall Tier)",
                "campaign_channel": "Automated Push Notification / Newsletter",
                "action_code": "AUTOMATED_NUDGE_LOW_COST",
                "notes": "Captures ~99% of potential churners; use low-cost automated nudges.",
            }
        if prob >= med_th:
            return {
                "tier": "Medium Watchlist",
                "campaign_channel": "Personalized Catalog Feed",
                "action_code": "STANDARD_RECOMMENDATION",
                "notes": "Monitor purchase cadence; keep in regular recommendation flow.",
            }
        return {
            "tier": "Low Risk (Retained)",
            "campaign_channel": "No Retention Spend Needed",
            "action_code": "NO_ACTION",
            "notes": "Active repeat buyer; avoid unnecessary discount margin erosion.",
        }

    def _prepare_matrix(self, records: List[Dict[str, Any]]) -> pd.DataFrame:
        cols = self.features
        df = pd.DataFrame(records)
        for col in cols:
            if col not in df.columns:
                df[col] = np.nan
        return df[cols].astype("float32").replace([np.inf, -np.inf], np.nan)

    def predict_batch(self, records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if self.bundle is None:
            raise RuntimeError(f"Model artifact not found at '{self.model_path}'.")
        if not records:
            return []

        X = self._prepare_matrix(records)
        raw_probs = np.asarray(self.bundle["model"].predict_proba(X)[:, 1], dtype=np.float64)

        calibrator = self.bundle.get("calibrator")
        if calibrator is not None:
            cal_probs = np.asarray(calibrator.predict_proba(self._logit(raw_probs))[:, 1], dtype=np.float64)
        else:
            cal_probs = raw_probs

        high_th = self.high_threshold
        med_th = self.medium_threshold

        outputs: List[Dict[str, Any]] = []
        for idx, rec in enumerate(records):
            prob = float(cal_probs[idx])
            raw_p = float(raw_probs[idx])
            risk_tier = "High" if prob >= high_th else ("Medium" if prob >= med_th else "Low")
            outputs.append({
                "customer_id": rec.get("customer_id"),
                "churn_probability": round(prob, 6),
                "raw_probability": round(raw_p, 6),
                "risk_tier": risk_tier,
                "is_churn_f2_mode": bool(prob >= high_th),
                "is_churn_balanced_mode": bool(prob >= 0.50),
                "thresholds": {
                    "f2_high_recall": round(high_th, 6),
                    "medium_watchlist": round(med_th, 6),
                    "balanced_cutoff": 0.50,
                },
                "recommended_action": self._recommend_action(prob, high_th, med_th),
            })
        return outputs

    def predict_one(self, customer_features: Dict[str, Any]) -> Dict[str, Any]:
        return self.predict_batch([customer_features])[0]

    def lookup_customer(self, customer_id: str) -> Optional[Dict[str, Any]]:
        return self.lookup_index.get(str(customer_id))

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "model_loaded": self.bundle is not None,
            "model_version": self.bundle.get("model_version", OFFLINE_BENCHMARKS["model_version"]) if self.bundle else "unloaded",
            "model_name": self.bundle.get("name", OFFLINE_BENCHMARKS["model_name"]) if self.bundle else "unloaded",
            "horizon_days": self.bundle.get("horizon_days", 90) if self.bundle else 90,
            "lookback_days": self.bundle.get("lookback_days", 180) if self.bundle else 180,
            "calibration_applied": bool(self.bundle.get("calibrator") is not None) if self.bundle else True,
            "thresholds": {
                "high_risk_f2": round(self.high_threshold, 6),
                "medium_risk": round(self.medium_threshold, 6),
                "balanced_050": 0.50,
            },
            "feature_count": len(self.features),
            "feature_names": self.features,
            "precomputed_customers_loaded": len(self.lookup_index),
            "offline_benchmarks": OFFLINE_BENCHMARKS,
        }


MODEL_PATH_ENV = os.getenv("CHURN_MODEL_PATH", str(DEFAULT_DIR / "churn_model.joblib"))
PRED_CSV_ENV = os.getenv("CHURN_PREDICTIONS_PATH", str(DEFAULT_DIR / "customer_churn_predictions.csv"))

engine = ChurnInferenceEngine(
    model_path=MODEL_PATH_ENV,
    predictions_csv_path=PRED_CSV_ENV,
    preload_lookup=True,
)

if FASTAPI_AVAILABLE:

    class CustomerPredictRequest(BaseModel):
        customer_id: Optional[str] = Field(default=None, description="Customer identifier")
        features: Dict[str, Optional[float]] = Field(
            ...,
            description="Dictionary mapping engineered feature names to numeric values (missing values allowed as null).",
        )

    class BatchPredictRequest(BaseModel):
        customers: List[CustomerPredictRequest] = Field(..., min_length=1, max_length=10000)

    app = FastAPI(
        title="H&M Customer Churn Prediction API (V3)",
        description="Production REST API serving calibrated 90-day churn probabilities.",
        version="3.0.0",
    )

    @app.get("/health", tags=["System"])
    def health_check() -> Dict[str, Any]:
        return {
            "status": "ok",
            "model_loaded": engine.bundle is not None,
            "lookup_records": len(engine.lookup_index),
        }

    @app.get("/api/v1/churn/model-info", tags=["Metadata"])
    def get_model_info() -> Dict[str, Any]:
        return engine.get_metadata()

    @app.get("/api/v1/churn/customer/{customer_id}", tags=["Inference"])
    def get_precomputed_customer_churn(customer_id: str) -> Dict[str, Any]:
        if not engine.lookup_index:
            raise HTTPException(status_code=503, detail="Batch predictions CSV not loaded on server.")
        record = engine.lookup_customer(customer_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"Customer '{customer_id}' not found.")
        return record

    @app.post("/api/v1/churn/predict", tags=["Inference"])
    def predict_single_customer(payload: CustomerPredictRequest) -> Dict[str, Any]:
        if engine.bundle is None:
            raise HTTPException(status_code=503, detail=f"Model artifact not found at '{engine.model_path}'.")
        rec = dict(payload.features)
        rec["customer_id"] = payload.customer_id
        return engine.predict_one(rec)

    @app.post("/api/v1/churn/predict-batch", tags=["Inference"])
    def predict_customer_batch(payload: BatchPredictRequest) -> Dict[str, Any]:
        if engine.bundle is None:
            raise HTTPException(status_code=503, detail=f"Model artifact not found at '{engine.model_path}'.")
        records = [dict(item.features, customer_id=item.customer_id) for item in payload.customers]
        preds = engine.predict_batch(records)
        return {"count": len(preds), "predictions": preds}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="H&M Customer Churn Backend Service")
    parser.add_argument("--self-test", action="store_true", help="Verify model loading and inference")
    args = parser.parse_args()
    if args.self_test:
        sample = {"customer_id": "test_user_001", "recency_days": 45.0, "active_purchase_days": 2.0}
        print(json.dumps(engine.predict_one(sample), indent=2))
    else:
        print("Start API server with: uvicorn churn_backend_service:app --host 0.0.0.0 --port 8000")
