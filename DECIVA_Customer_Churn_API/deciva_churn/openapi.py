"""The OpenAPI 3.0 document. openapi.json in the package root is this output; a test keeps them equal."""
from __future__ import annotations

from .contract import EXCLUSION_COLUMNS, HORIZON_DAYS, LOOKBACK_DAYS, PREDICTION_COLUMNS


def _ref(name):
    return {"$ref": f"#/components/schemas/{name}"}


def _obj(properties, required=None, **extra):
    return {"type": "object", "properties": properties, "required": list(properties) if required is None else required, **extra}


def _null(schema):
    return {**schema, "nullable": True} if "$ref" not in schema else {"allOf": [schema], "nullable": True}


STR, INT, NUM, DAY, TIME = {"type": "string"}, {"type": "integer", "minimum": 0}, {"type": "number"}, {"type": "string", "format": "date"}, {"type": "string", "format": "date-time"}


def build_openapi() -> dict:
    def fail(text):
        return {"description": text, "headers": {"X-Request-Id": {"schema": STR}}, "content": {"application/json": {"schema": _ref("ErrorResponse")}}}

    common = {"400": fail("Invalid header or field: INVALID_ORGANIZATION, INVALID_FIELD, AS_OF_IN_FUTURE, MISSING_FILE, INVALID_IDEMPOTENCY_KEY"),
              "401": fail("UNAUTHORIZED"), "404": fail("RUN_NOT_FOUND: no such run for this organization")}
    organization = {"name": "X-Organization-Id", "in": "header", "required": True, "schema": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,64}$"},
                    "description": "Set by the ASP.NET Core backend from the signed-in user's company. Never taken from the browser."}
    run_id = {"name": "run_id", "in": "path", "required": True, "schema": {"type": "string", "format": "uuid"}}
    run_ok = {"content": {"application/json": {"schema": _ref("Run")}}}

    def csv_get(summary, columns, operation):
        return {"get": {"summary": summary, "operationId": operation, "parameters": [organization, run_id], "responses": {
            "200": {"description": "UTF-8 CSV with the columns " + ", ".join(columns), "content": {"text/csv": {"schema": {"type": "string"}}}},
            **{k: common[k] for k in ("401", "404")}, "409": fail("RUN_NOT_SUCCEEDED"), "410": fail("RESULTS_EXPIRED")}}}

    file = {"type": "string", "format": "binary"}
    return {
        "openapi": "3.0.3",
        "info": {"title": "DECIVA Customer Churn API", "version": "1.0.0",
                 "description": f"Internal service. Scores customers with at least one purchase in the {LOOKBACK_DAYS} days ending at as_of_date for the risk of "
                                f"no purchase in the following {HORIZON_DAYS} days. Only the ASP.NET Core backend may call it."},
        "servers": [{"url": "http://localhost:8010"}],
        "security": [{"ApiKey": []}],
        "paths": {
            "/health": {"get": {"summary": "The process is running", "operationId": "health", "security": [], "responses": {
                "200": {"description": "Running", "content": {"application/json": {"schema": _obj({"status": {"type": "string", "enum": ["ok"]}})}}}}}},
            "/ready": {"get": {"summary": "The model is loaded and runs are accepted", "operationId": "ready", "security": [], "responses": {
                "200": {"description": "Ready", "content": {"application/json": {"schema": _ref("Readiness")}}},
                "503": {"description": "Not ready", "content": {"application/json": {"schema": _ref("Readiness")}}}}}},
            "/openapi.json": {"get": {"summary": "This document", "operationId": "openapi", "security": [], "responses": {"200": {"description": "OpenAPI 3.0"}}}},
            "/v1/churn/runs": {"post": {"summary": "Submit exports for scoring", "operationId": "createRun", "parameters": [organization, {
                "name": "Idempotency-Key", "in": "header", "required": False, "schema": {"type": "string", "pattern": "^[A-Za-z0-9._:-]{1,128}$"},
                "description": "Repeat the same key after a network error: the existing run is returned instead of a second one."}],
                "requestBody": {"required": True, "content": {"multipart/form-data": {"schema": _obj({
                    "as_of_date": {**DAY, "description": "Last day included. Must be a complete business day."},
                    "history_start": {**DAY, "description": "First day the transactions export covers. At least 179 days before as_of_date."},
                    "transactions": {**file, "description": "CSV or gzip CSV"}, "customers": file, "products": file})}}},
                "responses": {"202": {"description": "Accepted, or the existing run when Idempotent-Replay is true", "headers": {
                    "Location": {"schema": STR}, "Idempotent-Replay": {"schema": {"type": "string", "enum": ["true", "false"]}}}, **run_ok},
                    "400": common["400"], "401": common["401"], "409": fail("IDEMPOTENCY_KEY_REUSED"), "413": fail("REQUEST_TOO_LARGE"),
                    "429": {**fail("BUSY. Wait for Retry-After seconds."), "headers": {"Retry-After": {"schema": INT}}}, "503": fail("MODEL_NOT_READY")}}},
            "/v1/churn/runs/{run_id}": {"get": {"summary": "Status, counts, warnings or error", "operationId": "getRun", "parameters": [organization, run_id],
                "responses": {"200": {"description": "The run", **run_ok}, "401": common["401"], "404": common["404"]}}},
            "/v1/churn/runs/{run_id}/predictions.csv": csv_get("One row per scored customer", PREDICTION_COLUMNS, "getPredictions"),
            "/v1/churn/runs/{run_id}/exclusions.csv": csv_get("Customers that were not scored, with the reason", EXCLUSION_COLUMNS, "getExclusions"),
        },
        "components": {
            "securitySchemes": {"ApiKey": {"type": "apiKey", "in": "header", "name": "X-API-Key"}},
            "schemas": {
                "Model": _obj({"model_version": STR, "threshold_version": STR, "decision_threshold": NUM, "medium_threshold": NUM, "horizon_days": INT,
                               "lookback_days": INT, "artifact_sha256": STR, "is_test_fixture": {"type": "boolean"}}),
                "Problem": _obj({"code": STR, "message": STR}),
                "Readiness": _obj({"status": {"type": "string", "enum": ["ready", "not_ready"]}, "model": _null(_ref("Model")), "problem": _null(_ref("Problem"))}),
                "Counts": _obj({**{k: INT for k in ("transaction_rows_received", "transaction_rows_after_as_of", "transaction_rows_without_customer",
                    "duplicate_transaction_rows", "units_in_window", "customer_rows_received", "customers_known", "customers_eligible", "customers_excluded")},
                    "excluded_by_reason": {"type": "object", "additionalProperties": INT}, "customers_scored": INT, "predicted_churn": INT,
                    "by_risk_tier": _obj({"High": INT, "Medium": INT, "Low": INT})}),
                "Warning": _obj({"code": STR, "message": STR, "count": {"type": "integer", "nullable": True}}),
                "RunError": _obj({"code": STR, "message": STR, "details": {"type": "object"}}),
                "Predictions": _obj({"row_count": INT, "sha256": STR}),
                "Links": _obj({"self": STR, "predictions": _null(STR), "exclusions": _null(STR)}),
                "Run": _obj({"run_id": {"type": "string", "format": "uuid"}, "organization_id": STR,
                    "status": {"type": "string", "enum": ["queued", "running", "succeeded", "failed", "expired"]}, "as_of_date": DAY, "history_start": DAY,
                    "created_at": TIME, "started_at": _null(TIME), "finished_at": _null(TIME), "expires_at": _null(TIME), "model": _ref("Model"),
                    "counts": _null(_ref("Counts")), "warnings": {"type": "array", "items": _ref("Warning")}, "predictions": _null(_ref("Predictions")),
                    "error": _null(_ref("RunError")), "score_semantics": STR, "links": _ref("Links")}),
                "ErrorResponse": _obj({"error": _obj({"code": STR, "message": STR, "details": {"type": "object"}, "request_id": _null(STR)})}),
            }},
    }
