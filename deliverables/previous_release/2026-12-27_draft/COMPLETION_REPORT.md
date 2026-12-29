# Customer Churn: completion report

27 December 2026

**The software and the database design are finished and tested. The model is not in the package**, because its fitted file, `churn_model.joblib`, is not on this computer.
The API ZIP is therefore a **draft**: it can be installed and integrated, but it cannot score real customers.

## What can be sent now

| Package | Send it? |
|---|---|
| `DECIVA_Customer_Churn_Database_Design.zip` | **Yes.** It does not depend on the model |
| `DECIVA_Customer_Churn_API.zip` | **Yes, as a draft for integration work.** Not for production, and not for showing real scores |

## Results

| Area | Result | Basis |
|---|---|---|
| Feature processing | **PASS** | 740,816 real customers, 80 inputs each: identical to the notebook. Later sales change nothing |
| Real inference | **BLOCKED** | Model file missing |
| Flask API | **PASS** | 62 tests passed, 1 skipped because it needs the real model |
| .NET integration | **PASS** | 19 tests against a live Flask process, and the sample program |
| Tenant isolation | **PASS** in service and C# client | The database rules are a design and were not run on SQL Server |
| Database design | **PASS** as a design | 11 tables, 13 foreign keys, all queries run in DuckDB. Not run on SQL Server |
| KPI documentation | **PASS** | Every example number recalculated by its query. Same guide in both ZIPs |
| Leakage review | **FAIL** | Review done; one serious problem is open (below) |
| Predictive validity | **BLOCKED** | Model file missing, and no unused test period exists |
| Bias assessment | **BLOCKED** | Model file missing. The script is ready |
| Clean ZIP installation | **PASS** as a draft | Both extracted elsewhere; API installed from scratch, all tests repeated there, 9 of 9 Postman requests replayed by a script |

API, .NET and installation tests use a **synthetic stand-in model** that learned random numbers. The service refuses it unless a test setting is on. It proves that the software works, and says nothing about churn.

## Blocker: the model file

| | |
|---|---|
| Missing | `churn_model.joblib`, and `customer_churn_predictions.csv` for comparison |
| Created by | Notebook cell 29, in `churn_outputs_v3` on the PC where the notebook was run |
| Searched | All drives of this computer, the old project ZIP, Google Drive by file name |
| Do this | On that PC, run `development/export_model_from_training_pc.py` in the notebook's folder. It only copies. Then follow `development/README.md` |

If the file no longer exists, the model has to be trained again. That needs your approval.

## Risks

1. **Leakage (high, not proven).** Club status, news settings and age come from one undated table saved at the end of the data, but were used for dates up to 14 months earlier. Club status is the model's most important input.
   Customers with status `PRE-CREATE` churned 16 to 22 percentage points more than comparable `ACTIVE` customers.
2. **The model's threshold is of little use.** It flags 92% of customers. Choosing the 10% with the highest scores is better: 83% of them churned in the notebook's test, against 67% for a simple "last purchase" rule.
3. **The test period was used for four model versions,** so the reported ROC-AUC of 0.771 is probably somewhat optimistic.
4. **H&M only.** Prices, department numbers and club statuses are H&M's. Other companies need their own model.
5. **Not tested:** SQL Server, Linux, speed with the real model (with the small stand-in: 81 seconds and 3.4 GB of memory for all H&M customers).

Details and evidence: `development/MODEL_AUDIT.md`.

## Backend tasks

1. Put a customer on each sale (`SalesTransactions.CustomerId`). The Product Demand design has none, and churn cannot work without it.
2. Add the four churn tables and the listed columns to the DECIVA ERD, and test the SQL on SQL Server.
3. Implement the 7 methods of `IChurnDataStore` with EF Core. `SampleDataStore.cs` shows each one.
4. Schedule a monthly refresh.
5. Choose KPIs from the guide and build the endpoints. All endpoints in it are proposals.

## Decisions for you

1. Who can get the model file from the training PC?
2. Which customers count as "priority": the top 10%, or a fixed limit?
3. After the acceptance checks: do you approve retraining without the undated profile fields? Nothing has been trained so far.

## What was created

| Folder | Content |
|---|---|
| `DECIVA_Customer_Churn_API/` | Source of the API ZIP and of the database design |
| `development/` | Audit, evaluation scripts, result files, PDF and ZIP builders. Not for handoff |
| `deliverables/` | The two ZIPs and this report |
| `.venv/` | Python packages of this project only |

The 19 original project files are unchanged (SHA-256 before and after). The Product Demand project was only read.
Neither ZIP contains a real customer ID (compared with all 1,371,980), a private path, a password or a notebook.

| ZIP | SHA-256 |
|---|---|
| `DECIVA_Customer_Churn_API.zip` | `a03bce1dc4163f5552e764667a342321b65a742f8c25177052c1b6ce46b39a59` |
| `DECIVA_Customer_Churn_Database_Design.zip` | `f62b505831db6eedf05eaf0343a9d7ddbe1fbb2944c61fedb61819c36c7fb0d0` |
