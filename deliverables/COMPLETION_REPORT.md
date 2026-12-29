# Customer Churn: completion report

30 December 2026. Replaces the draft of 27 December, which is kept in `previous_release/2026-12-27_draft/`.

**The API package is complete and no longer a draft: the model is in it and tested.** It is ready for integration.
**The model is not approved for business decisions**, because two known problems are still open (below).

## The model file is regenerated, not the original

The original `churn_model.joblib` was not found: not in this project, its ZIP files, or anywhere in the GradProject folder and its archives.
With your approval it was trained again by running the notebook's own cells, unchanged.

| Compared with the original run | Difference |
|---|---|
| ROC-AUC 0.7706, average precision 0.7376, Brier 0.1958 and 11 other saved values | **0, to the last digit** |
| Confusion matrix (10,867 / 66,272 / 660 / 72,201) | **0 customers** |
| All 8 candidate models: accuracy and number of trees | **0** |
| 10 customer scores and 1 test score still visible in the notebook | **0** |
| Permutation importance of the inputs | Below 0.00000001 |

| | |
|---|---|
| Created | 29 December 2026, 23:22 UTC |
| Versions | Python 3.13.15 (original: 3.14.6), xgboost 3.4.1 (same as the original), scikit-learn 1.10.0, numpy 2.5.5, pandas 3.1.2, scipy 1.18.1, joblib 1.6.0, duckdb 2.0.1 |
| SHA-256 | `f8138c654623baffd73ed4d83276c1bdc4cbfa4ed736dd31099a637567abed6a` |

The original run did not record its other versions. The two files themselves cannot be compared.

## Results

| Area | Result | Basis |
|---|---|---|
| Feature processing | **PASS** | 740,816 real customers, 80 inputs each: identical to the notebook |
| Real inference | **PASS** | Same scores as the notebook for all 740,816 customers (largest difference 0.0000011) |
| Flask API | **PASS** | 63 tests with the synthetic model, 63 with the real one |
| .NET integration | **PASS** | 19 tests with the synthetic model, 18 with the real one, and the sample program |
| Tenant isolation | **PASS** in service and C# client | The database rules were not run on SQL Server |
| Database design | **PASS** as a design | Queries run in DuckDB, not on SQL Server |
| KPI documentation | **PASS** | Example numbers recalculated by the queries. Same guide in both ZIPs |
| Leakage review | **FAIL** | One serious problem is open |
| Predictive validity | **PASS** for the reported test, **BLOCKED** for new data | Reproduced exactly. No unused test period exists |
| Bias assessment | **PASS**: done, with findings | See below |
| Clean ZIP installation | **PASS** | Installed from scratch in another folder, all tests repeated there |

## Open problems

1. **Leakage (high, not proven).** Club status, news settings and age come from one undated table saved at the end of the data, but were used for dates up to 14 months earlier. Club status is the most important input.
   New: customers with status `PRE-CREATE` are 3% of all customers but **26% of the 10% with the highest scores**. The problem affects the list you would contact, not only the statistics.
2. **The threshold flags 92% of customers.** Choose by rank instead: 83% of the 10% with the highest scores churned, against 67% for a simple "last purchase" rule.
3. **Scores are 3 points too high on average,** and 8 points for customers who only buy in stores. Use them as a ranking, not as exact probabilities.
4. **The top 10% are almost only one-time buyers** (95%). Loyal customers are never selected.
5. **The test period was used for four model versions,** so the results are probably somewhat optimistic.
6. **H&M only.** Other companies need their own model.
7. **Not tested:** SQL Server, Linux.

Nothing was changed in the model to hide or fix these. Details: `development/MODEL_AUDIT.md`.

## Backend tasks

1. Put a customer on each sale (`SalesTransactions.CustomerId`). Churn cannot work without it.
2. Add the four churn tables and the listed columns to the DECIVA ERD, and test the SQL on SQL Server.
3. Implement the 7 methods of `IChurnDataStore` with EF Core. `SampleDataStore.cs` shows each one.
4. Schedule a monthly refresh. A full H&M run takes 83 seconds and 3.4 GB of memory.
5. Choose KPIs from the guide and build the endpoints.
6. Replace the draft of 27 December wherever it was already copied.

## Decisions for you

1. Which customers count as "priority": the top 10%, or a fixed limit?
2. Do you approve training a second model without the undated profile fields, to settle the leakage question? Nothing like this has been started.

| ZIP | SHA-256 |
|---|---|
| `DECIVA_Customer_Churn_API.zip` | `f4323d9c3429b900a828ce0b5987243d3e7fd280ce4d97f0c498a5f52853827a` |
| `DECIVA_Customer_Churn_Database_Design.zip` | `c6e30a8c03ab8bbf98137254bba6846e6bbc904367137fc22e7136820556d81a` |
