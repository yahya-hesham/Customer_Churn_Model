# Backend Integration Guide — Customer Churn Service (churn_v3_xgb_full)

## Files to Hand Off to Backend Team
1. `churn_backend_service.py` — Production inference engine & FastAPI REST API server
2. `churn_model.joblib` — Serialized calibrated XGBoost model bundle (`80` features)
3. `customer_churn_predictions.csv` — Pre-scored active customers (`740,816` rows as of `2020-09-22`)

## Run REST API
```bash
pip install fastapi uvicorn joblib numpy pandas scikit-learn "xgboost>=2.0" pydantic
uvicorn churn_backend_service:app --host 0.0.0.0 --port 8000
```
Open Swagger documentation at: `http://localhost:8000/docs`
