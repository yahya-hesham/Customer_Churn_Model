# Backend integration

For the ASP.NET Core developer. No machine learning knowledge needed.

## Who does what

| ASP.NET Core and SQL Server | Python service |
|---|---|
| Sign-in, company context, permissions | Checks the internal key |
| Imports, business validation, duplicate prevention | Checks the three exports it receives |
| Scheduling, job tracking, storage | Calculates the model inputs and the scores |
| Public API and **all KPIs** ([KPI guide](../database_design/CHURN_KPIS_FOR_BACKEND.md)) | Never reads SQL Server, never trains |

The browser never calls the Python service. Reading a page or a KPI never starts a scoring run.

## One refresh, step by step

`ChurnRefresher` in [dotnet/Deciva.CustomerChurn](../dotnet/Deciva.CustomerChurn) already does all of this:

1. **Choose the date.** `as_of_date` is the last day whose sales are completely imported. `history_start` is 179 days earlier.
2. **Save an attempt** with a new idempotency key, before anything is sent.
3. **Export and submit** three gzip CSV files with `POST /v1/churn/runs`. The answer is 202 with a `run_id`.
4. **Save the run ID** with the organization.
5. **Poll** `GET /v1/churn/runs/{run_id}` until `succeeded` or `failed`.
6. **Download** `predictions.csv` and `exclusions.csv`. The client checks the SHA-256.
7. **Verify** organization, run, date, model and threshold version, unique customers, score range, and row count.
8. **Store and activate** everything in one database transaction. If anything fails, the previous result stays active.

If the process stops anywhere, call `RefreshAsync` again with the same date: it continues the open attempt.

## What you write

```csharp
builder.Services.AddCustomerChurn(builder.Configuration);   // client and health check
builder.Services.AddChurnRefresh<SqlChurnDataStore>();      // your class
```

`SqlChurnDataStore` implements [IChurnDataStore](../dotnet/Deciva.CustomerChurn/IChurnDataStore.cs).
`SampleDataStore` in [dotnet/Sample](../dotnet/Sample) shows the rules in memory. It is not a database integration.

| Method | What to do with EF Core / SQL Server | SQL |
|---|---|---|
| `GetHistoryStartAsync` | Return `Organizations.SalesHistoryStart` | Query 1 |
| `CreateExports` | Stream each query with a `DbDataReader` and `ChurnCsv.Line(...)`. Do not load the sales into memory | Queries 2 to 4 |
| `FindOpenAttemptAsync` | The `ChurnRuns` row for this organization and date with status Pending or Running | |
| `SaveAttemptAsync` | Insert a `ChurnRuns` row, status Pending. Two workers must not create two: use `sp_getapplock` per organization | |
| `RecordRunAsync` | Store `ServiceRunId`, model version, threshold, counts, warnings. Status stays Running until activation | |
| `FailAttemptAsync` | Status Failed plus code and message. Never touch the active run | |
| `ActivateAsync` | `SqlBulkCopy` into a staging table, then query 5, in **one transaction**. Read both streams to the end: the last checks run after the last row | Query 5 |

Queries: [example_queries.sql](../database_design/example_queries.sql). Tables: [reference_schema.sql](../database_design/reference_schema.sql).

You also write: the scheduled job, the public endpoints, authorization, KPIs, and the daily outcome job (query 8).

### Organization

`X-Organization-Id` accepts 1 to 64 letters, digits, `_` and `-`. Send your own `OrganizationId` as text. Take it from the signed-in user or the
job, never from request input. The service returns 404 for a run of another organization, the same as for a run that does not exist.

### Settings

```json
{ "ChurnApi": { "BaseUrl": "http://localhost:8010", "PollInterval": "00:00:03", "BusyTimeout": "00:30:00", "RunTimeout": "01:00:00" } }
```

Keep the key out of the file: `dotnet user-secrets set ChurnApi:ApiKey "..."` or the environment variable `ChurnApi__ApiKey`.

## API

| Request | Answer |
|---|---|
| `GET /health` | 200 when the process runs |
| `GET /ready` | 200 when a model is loaded, otherwise 503 with the reason |
| `POST /v1/churn/runs` | 202 and the run. Form fields `as_of_date`, `history_start`, files `transactions`, `customers`, `products` |
| `GET /v1/churn/runs/{run_id}` | Status, counts, warnings, error |
| `GET /v1/churn/runs/{run_id}/predictions.csv` | Scored customers |
| `GET /v1/churn/runs/{run_id}/exclusions.csv` | Customers that were not scored, with the reason |

`/v1` requests need `X-API-Key` and `X-Organization-Id`. Full description: [openapi.json](../openapi.json).

| Status | Meaning | What to do |
|---|---|---|
| 400 | A field, header or file is missing or wrong | Fix the call |
| 401 | Wrong key | Fix the configuration |
| 404 | No such run for this organization | Start a new attempt |
| 409 `IDEMPOTENCY_KEY_REUSED` | Same key, different data: the sales changed since the first try | New attempt with a new key |
| 409 `RUN_NOT_SUCCEEDED` | Results requested too early or from a failed run | Check the status first |
| 410 | Results deleted after 7 days | New attempt |
| 413 | More than 1 GB | Send gzip (the client does) |
| 429 `BUSY` | 4 runs are already waiting or running | Wait for `Retry-After` |
| 503 `MODEL_NOT_READY` | No model loaded | See `/ready` |

A run with status `failed` has an `error.code`. The codes are in the [data contract](DATA_CONTRACT.md). `INTERRUPTED`, `MODEL_CHANGED` and `INTERNAL_ERROR` may be tried
again with a new key. The other codes need a corrected export.

## How often

**Once a month, after the last day of the month is imported.** The model was trained on dates 30 days apart, and it looks 90 days ahead, so daily
runs add little. Weekly also works. Runs of different dates are kept side by side, which the KPI history needs.

## Operation

- **Runs are processed one at a time.** Up to 4 may wait or run. A full H&M export (8 million lines, 740,816 customers) took 83 seconds and 3.4 GB of memory.
- **One process per data folder.** A second process with the same folder refuses to start.
- **Uploads are deleted** when a run ends. Results are kept 7 days, the run list 90 days. Both can be changed in the settings.
- **After a crash** a running job becomes `failed` with `INTERRUPTED`, and waiting jobs continue.
- **Logs** contain request, run and organization IDs, never customer IDs or file contents.
- **Network.** Use it on localhost or a private network. It has no TLS: put a reverse proxy in front if traffic leaves the machine. The web server
  stores an upload in the system temp folder before the key is checked, so do not expose the port.
- **Key change.** Set two keys separated by a comma, move the backend to the new one, then remove the old one.

## Coming from the old FastAPI script

`churn_outputs_v3/churn_backend_service.py` was never connected to DECIVA. It is unchanged, but do not use it for integration:

| Old | New |
|---|---|
| The caller sends 80 calculated values | The caller sends business exports |
| Missing values silently count as "unknown" | The export is checked and the run is rejected |
| One shared `customer_churn_predictions.csv` for everyone | Results belong to one organization and run |
| No key | `X-API-Key` and `X-Organization-Id` |
| `recommended_action` with vouchers from 0.72 | Removed. That limit is not in the model. Actions are a business decision in the backend |

## One Flask app for several models, later

`create_blueprint(RunService(settings).start())` from `deciva_churn` can be registered in a common Flask host. It only uses addresses under `/v1/churn` and
changes no application setting. `/health`, `/ready` and `/openapi.json` belong to the host.
