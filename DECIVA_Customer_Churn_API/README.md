# DECIVA Customer Churn API

> **Ready for integration. Not approved for business decisions.** The model is included and tested; it was [regenerated](model/README.md) from the original notebook.
> Two problems are open: customer profile fields that probably leak later information, and a threshold that flags 92% of customers. See [LIMITATIONS.md](docs/LIMITATIONS.md).

A Python service that estimates, for each recently active customer, **the probability of making no purchase in the next 90 days**.
The ASP.NET Core backend sends three ordinary CSV exports and gets one row per scored customer. Nobody calculates model inputs by hand.

## Start (Windows PowerShell)

Needs Python 3.13.

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
$env:DECIVA_CHURN_API_KEYS = "replace-with-a-long-random-key"
.venv\Scripts\python run.py
```

`http://localhost:8010/health` answers `{"status":"ok"}`. `http://localhost:8010/ready` answers 200 with the model version. Stop with Ctrl+C.
All settings: [settings.example.ps1](settings.example.ps1).

## Try the whole flow with the example files

The example customers are invented, so their scores mean nothing. Start the service as above.

In a second window (`curl.exe`, not `curl`):

```powershell
$h = "-H", "X-API-Key: replace-with-a-long-random-key", "-H", "X-Organization-Id: demo-company"
curl.exe $h -F as_of_date=2020-09-22 -F history_start=2020-03-27 -F "transactions=@examples/sample_transactions.csv" -F "customers=@examples/sample_customers.csv" -F "products=@examples/sample_products.csv" http://localhost:8010/v1/churn/runs
curl.exe $h http://localhost:8010/v1/churn/runs/RUN_ID
curl.exe $h http://localhost:8010/v1/churn/runs/RUN_ID/predictions.csv
```

## Where to look

| File | Content |
|---|---|
| [docs/BACKEND_INTEGRATION.md](docs/BACKEND_INTEGRATION.md) | **Backend developer: start here** |
| [docs/DATA_CONTRACT.md](docs/DATA_CONTRACT.md) | The three input files, the output files and every check |
| [database_design/CHURN_DATABASE_DESIGN.md](database_design/CHURN_DATABASE_DESIGN.md) ([PDF](database_design/CHURN_DATABASE_DESIGN.pdf)) | Tables, ERD, reference SQL |
| [database_design/CHURN_KPIS_FOR_BACKEND.md](database_design/CHURN_KPIS_FOR_BACKEND.md) ([PDF](database_design/CHURN_KPIS_FOR_BACKEND.pdf)) | **KPIs the backend can offer**, with SQL and worked examples |
| [dotnet/](dotnet/) | C# client library, runnable sample, tests |
| [openapi.json](openapi.json), [postman/](postman/) | API description and ready requests |
| [docs/MODEL_CARD.md](docs/MODEL_CARD.md), [docs/LIMITATIONS.md](docs/LIMITATIONS.md) | What the score means, how good it is, what it must not be used for |
| [docs/FEATURE_SPECIFICATION.md](docs/FEATURE_SPECIFICATION.md) | The 80 model inputs |
| [docs/VALIDATION_REPORT.md](docs/VALIDATION_REPORT.md) | What was tested, with results |

## Tests

```powershell
.venv\Scripts\python -m pip install -r requirements-test.txt
.venv\Scripts\python -m pytest -n 4
powershell -ExecutionPolicy Bypass -File run_dotnet_tests.ps1      # also needs the .NET SDK 8 or newer
```

The tests use a small synthetic model with fixed settings. To run them with the real one:

```powershell
$env:DECIVA_CHURN_TEST_REAL_MODEL = "1"; .venv\Scripts\python -m pytest -n 4; Remove-Item Env:DECIVA_CHURN_TEST_REAL_MODEL
powershell -ExecutionPolicy Bypass -File run_dotnet_tests.ps1 -RealModel
```
