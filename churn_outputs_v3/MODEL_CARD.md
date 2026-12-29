# Model Card — Customer Churn Prediction (churn_v3_xgb_full)

* **Algorithm:** XGBoost (`tree_method="hist"`, `device="cuda"`, `variant={"colsample_bytree": 0.55, "learning_rate": 0.03, "max_depth": 6, "min_child_weight": 30}`)
* **Target Definition:** Binary churn (`1` = no purchase within `90` days after snapshot; `0` = at least one purchase)
* **Lookback Window:** `180` days | **Training Snapshots:** `6` snapshots
* **Feature Count:** `80` features (`18` Trial-1 + `18` Trial-2 + `31` Trial-3 + `13` V3 momentum & profile)
* **Unseen Test Snapshot (`2020-06-24`):** ROC-AUC `0.7706` | Average Precision `0.7376` | Lift@10% `1.7102` | Brier `0.1958`
* **Operating Thresholds:** High-risk F2 `0.1650` | Medium-risk `0.0825` | Balanced `0.5000`
