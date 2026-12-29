"""The data contract: columns, accepted header aliases, fixed model periods."""
from __future__ import annotations

HORIZON_DAYS = 90
LOOKBACK_DAYS = 180
SCORE_SEMANTICS = "calibrated_probability_of_no_purchase_in_the_90_days_after_as_of_date"

# canonical name -> accepted headers (case-insensitive). The aliases are the training notebook's.
REQUIRED = {
    "transactions": {
        "customer_id": ("customer_id", "customerid"),
        "transaction_date": ("transaction_date", "t_dat", "purchase_date", "sale_date", "date"),
        "article_id": ("article_id", "product_id", "articleid"),
        "price": ("price", "unit_price", "purchase_price"),
        "sales_channel_id": ("sales_channel_id", "channel", "sales_channel", "channel_id"),
    },
    "customers": {
        "customer_id": ("customer_id", "customerid"),
        "age": ("age",),
        "fn": ("fn",),
        "active": ("active",),
        "club_member_status": ("club_member_status",),
        "fashion_news_frequency": ("fashion_news_frequency",),
    },
    "products": {
        "article_id": ("article_id", "product_id", "articleid"),
        "product_type_no": ("product_type_no",),
        "product_group_name": ("product_group_name",),
        "graphical_appearance_no": ("graphical_appearance_no",),
        "colour_group_code": ("colour_group_code",),
        "department_no": ("department_no",),
        "index_group_no": ("index_group_no",),
        "garment_group_no": ("garment_group_no",),
    },
}
OPTIONAL = {
    "transactions": {"transaction_line_id": ("transaction_line_id",), "quantity": ("quantity",)},
    "customers": {},
    "products": {},
}
FILES = tuple(REQUIRED)

CLUB_CODES = {"ACTIVE": 2.0, "PRE-CREATE": 1.0, "LEFT CLUB": 0.0}
NEWS_CODES = {"REGULARLY": 2.0, "MONTHLY": 1.0, "NONE": 0.0}
UNKNOWN_CATEGORIES = ("", "UNKNOWN")

# Largest price in the H&M training history. H&M published scaled prices, not currency.
TRAINING_MAX_PRICE = 0.5915254354476929
MIN_PRODUCT_COVERAGE = 0.5             # the notebook's own limit
MAX_QUANTITY = 1000
MODEL_TRAINED_THROUGH = "2020-06-24"   # last day of any outcome used for fitting, calibration or thresholds
HISTORY_VALIDATED_THROUGH = "2020-09-22"

PREDICTION_COLUMNS = ("organization_id", "run_id", "customer_id", "as_of_date", "horizon_days", "churn_probability",
                      "predicted_churn", "risk_tier", "model_version", "threshold_version")
EXCLUSION_COLUMNS = ("customer_id", "reason")
