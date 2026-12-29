# DECIVA | Prepare the existing Customer Churn model for backend integration

You are working locally in VS Code on Windows in my existing `Customer_Churn_Model` workspace. This is a fresh session. Treat this document as my implementation request. Inspect the files, make the changes, run the tests, fix failures, and build the handoff packages. Continue beyond the plan. Give me a short progress summary after the audit and continue with all unblocked work.

## Goal and boundaries

DECIVA uses ASP.NET Core, EF Core and SQL Server with internal Python ML services. We already packaged Product Demand. Follow its engineering pattern below, adapting the data contract and evaluation to churn. You can complete this without access to any other project or previous conversation.

- Keep **Flask**. Deliver **Customer Churn as a standalone service now**. Later we will register multiple model modules in one Flask app. Do not merge projects, change Product Demand, build a shared host, migrate to FastAPI or implement UI.
- ASP.NET Core owns authentication, company context, file imports, business validation, duplicate prevention, SQL storage, scheduling, job tracking, public APIs and KPI calculations. Python owns ML input validation, feature engineering, preprocessing and scoring. Python has no direct SQL Server dependency.
- Preserve my original files, trained model and experiments. Work in new, clearly named folders. Reuse working code. Avoid duplicate source trees and unnecessary infrastructure. Use a project-local virtual environment and install required packages there only. No Docker or live SQL Server work in this phase.
- Improve the implementation and evaluate the existing model. Do not silently change the target, feature meanings, preprocessing, decision threshold or model. Do not train, refit, recalibrate or replace the model without my approval. Keep training offline and separate from inference. A new upload must never trigger training.

## 1. Audit the actual project first

Start with the churn notebook, `churn_outputs_v3/churn_backend_service.py`, `BACKEND_HANDOFF_README.md`, `MODEL_CARD.md`, `evaluation_metrics.json`, `split_summary.csv`, model comparisons, purchase-gap diagnostics and robustness reports. Inspect the cleaned source files, including customers and articles, and locate purchase history in the workspace. Trace the notebook's actual reads, transforms, split dates, selected trial and export statements. Inspect cells before executing anything. Avoid accidentally running training cells.

Find the fitted model, feature list and order, encoders, imputers, scalers, calibrator, threshold and any lookup tables that the selected inference path actually uses. Some may be bundled or unnecessary. Verify the algorithm, positive-class mapping, version, dependencies and artifact hashes from evidence. A notebook filename or metrics report alone cannot prove which model is deployed.

If an artifact or transaction history is missing, identify the exact missing dependency, expected location and the notebook step that creates it. If possible, prepare an export-only snippet for an existing fitted session. Keep working on independent tasks. Never substitute a mock model or historical scores for real inference. Mark affected checks BLOCKED and any incomplete ZIP clearly as a draft.

## 2. Establish exactly what churn means

Write down the actual prediction unit, customer eligibility, as-of cutoff, time zone, lookback, minimum required history, prediction horizon, positive label, how returns and cancellations count, and how the threshold was chosen. Give one dated example with inclusive and exclusive boundaries. State whether the target measures future inactivity, an existing inactive state or something else. Verify that model outputs support the stated business claim.

Derive these rules from this project. Do not copy Product Demand's weekly cadence, 13-week minimum, numeric article IDs or 25 features. Do not assume a 30/60/90-day horizon or a 0.5 threshold. Document conflicts and ask only about genuinely unresolved decisions. Recommend a refresh schedule consistent with the model.

## 3. Build automatic validation and feature engineering

The .NET developer must be able to send ordinary business records. The main scoring endpoint must work without anyone manually calculating ML features or running notebooks.

1. Specify the smallest sufficient exports, usually customers and historical transactions. Include products or other tables only when needed. Give exact headers, types, null rules, keys, history requirements, units and sample rows. Accept UTF-8 CSV and gzip CSV via multipart upload. Read large exports in bounded chunks where feasible.
2. Preserve customer IDs as opaque strings, including leading zeros and long H&M identifiers. Scope each run to one organization. Check file integrity, schema, types, dates, missing IDs, duplicate customer keys, orphan references, impossible values and history coverage. Define which checks reject the run, warn or exclude a row. Use stable transaction-line keys for deduplication where available. Repeated customer purchases can be legitimate.
3. Enforce the cutoff before all aggregations, joins, imputation and eligibility checks. Do not require future outcomes for scoring. Define behavior for new customers, customers with no purchases, insufficient history, missing fields and unseen categories. Report exclusions with reasons. Never map an unscored customer to low risk.
4. Implement the actual feature and preprocessing pipeline in reusable Python modules. Load fitted transforms once per process as appropriate. Never fit on an incoming batch. Document every feature, source columns, formula, time boundaries, missing-value rule, dtype and order. Verify parity with the original feature builder and predictions for matching customers at matching cutoffs. Report discrepancies and tolerances.
5. Return one record per scored customer with customer ID, score semantics, predicted class if supported and optional documented risk band. Associate it with organization, run, as-of date, horizon, model version and threshold version. Validate unique keys, finite scores and probability bounds where applicable. Return run counts and warnings. Keep decision thresholds distinct from proposed business risk bands.

## 4. Follow the Product Demand run workflow

Use a uniquely named package such as `deciva_churn`, a Flask application factory and a Blueprint under `/v1/churn`. Keep scoring independent of Flask. Isolate settings, model paths, temporary files and run outputs. Make the host and port configurable. Keep root health endpoints in the standalone host so a future common host can register the Blueprint without conflicts. Preserve existing working client contracts where feasible and document any migration.

Provide and test this minimum internal API, or document equivalent existing routes.

| Method and path | Expected behavior |
|---|---|
| GET /health and GET /ready | Process and model readiness separately |
| GET /openapi.json | Accurate request, response and error schemas |
| POST /v1/churn/runs | Accept business exports and as-of date, return HTTP 202 and run ID |
| GET /v1/churn/runs/{run_id} | Return queued, running, succeeded or failed with counts, warnings or error details |
| GET /v1/churn/runs/{run_id}/predictions.csv | Stream results for that successful run only |

Use internal service authentication such as X-API-Key from configuration, a trusted organization context, request limits, safe temporary storage, structured errors, redacted logging and a documented retention policy. Protect status and result access by organization and run ID. Never expose a shared latest result across companies. Handle retries, duplicate submissions, interrupted runs, cleanup and concurrent jobs without overwriting results. A bounded single worker with documented busy/retry behavior is acceptable.

Provide a typed C# HttpClient, DTOs, dependency injection, settings example, health check, async refresher, cancellation/timeouts and a storage interface such as IChurnDataStore with a runnable sample. The flow is export, submit, save the organization/run mapping, poll, download, verify, then persist. Validate organization, run, cutoff, model version, customer mapping, uniqueness and expected count. Activate complete results atomically. Failed or partial runs must preserve the last valid results. Explain exactly what the backend developer must implement with EF Core. Keep sample storage separate from real database integration.

## 5. Audit leakage, accuracy and bias

Run reproducible checks using the existing fitted model and real data wherever available. Keep historical reported metrics, independently reproduced results and exploratory diagnostics in separate sections.

- **Leakage.** Trace the target and every feature to its source dates. Look for future purchases, current customer attributes unavailable at historical cutoffs, target-derived fields, full-dataset aggregates, preprocessing or resampling before splitting, duplicate snapshots, overlapping label windows and test-set use for model or threshold selection. Repeated customers across dates require justification. Check that training outcomes were observable before evaluation began. Report evidence, severity, affected rows and proposed fixes.
- **Cutoff regression test.** Score the same customer snapshot twice, once with future transactions removed and once with future transactions added or changed. Features and predictions must remain identical, or future rows must be explicitly rejected according to the contract. Test boundary dates. Separately show that future transactions can change a matured evaluation label. Inspect static attributes for historical availability.
- **Evaluation.** Use a genuinely untouched chronological holdout with fully observed future labels and a model that did not train on those outcomes. Exclude right-censored cases and report coverage. Earlier dates scored with a later-trained model cannot establish out-of-sample accuracy. If no valid holdout exists, explain what is missing and provide a runnable evaluation script for later use.
- **Classification.** At the frozen threshold report customer counts, churn prevalence, confusion matrix, accuracy, precision, recall, F1, ROC-AUC and PR-AUC with its definition, where valid. Compare with a majority baseline and a simple recency rule if appropriate. Show lift or precision at a clearly stated outreach capacity. Explain false-positive and false-negative tradeoffs. Never tune on the final test set.
- **Bias and calibration.** Compare average predicted risk with observed churn, show reliability bins and Brier score when valid probabilities exist. Check false-positive rates, false-negative rates, precision, recall and calibration by relevant available cohorts such as tenure, activity and time period. Report sample sizes and uncertainty, flag sparse groups and avoid unsupported fairness claims. Never infer sensitive attributes. If scores are ranks, class-weighted outputs or uncalibrated estimates, document what can safely be inferred.

If serious leakage appears, keep the original evidence and report its impact. Separate software readiness from model approval. Prepare a remediation plan and request approval before retraining.

## 6. Support the backend team while the ERD is being designed

Create `database_design/` early and include it in both deliverables. Provide a readable PDF, Markdown source, Mermaid ERD with keys and cardinalities, data dictionary, reference SQL Server DDL and example queries. Use example names where no finalized schema exists. Label required inputs, derived features, optional optimizations and open business decisions.

Reuse Organizations, Customers, sales, model and model-version entities where compatible. Propose churn runs, per-customer predictions and matured outcomes. Specify organization-safe foreign keys, external-to-internal customer ID mapping, uniqueness per run/customer, reruns, one active successful run per organization and scoring period for the same target/horizon, historical versions and indexes. Include export, atomic activation, retrieval and outcome evaluation examples. No SQL migrations or live database execution.

## 7. Mandatory backend KPI guide inside BOTH ZIPs

Create `database_design/CHURN_KPIS_FOR_BACKEND.md` and a readable PDF counterpart. Link them from the main README and backend integration guide. Give the team a prioritized selection of recommended KPIs to choose from. Do not design UI.

State prominently that **ASP.NET Core owns the public KPI endpoints and can aggregate stored churn results in SQL Server. Python performs scoring. Reading KPIs must never rerun the model.** Mark suggested .NET endpoints as proposed unless implemented and tested.

For each KPI give its business meaning, formula, numerator, denominator, exact source fields, scope, filters, zero/null behavior and a worked example. Include sample SQL, proposed endpoint names and one example JSON response. Classify each KPI by data availability.

- **Available after scoring, subject to the real output contract.** Eligible customers, scored customers, coverage, high-risk count and share, and risk distribution. State exactly how eligibility counts are captured. Include mean risk and expected churn count using the sum of probabilities only when their interpretation and calibration justify it.
- **Requires history or extra business fields.** Risk movement on matched customer cohorts, newly high-risk customers, segment breakdown and any value-at-risk estimate. Document missing dependencies, units and assumptions.
- **Requires complete future outcomes.** Actual churn rate, precision, recall, false-positive rate and calibration gap for the original scored cohort. Do not treat predicted high-risk share as actual churn. Do not count immature or unknown outcomes as retained.

Show how to select the authorized company's active successful run, avoid counting reruns twice, handle threshold/version changes and prevent joins to transaction lines from multiplying customer counts. Use a small fictional dataset with hand-checkable results to verify the formulas.

## 8. Verify, package and report

Run unit tests, Flask HTTP tests, real artifact inference, feature parity, cutoff tests, authentication, cross-organization access, invalid inputs, failed jobs, concurrent runs, result counts and C# integration against a live local Flask process. Use synthetic fixtures for edge cases and keep them separate from model evaluation. Include a Postman collection, OpenAPI, pinned tested dependencies, Windows PowerShell setup and a short end-to-end example. Measure runtime and memory when feasible.

Create these deliverables under `deliverables/` and keep the developer workspace tidy.

1. `DECIVA_Customer_Churn_API.zip` containing the standalone Flask service, approved artifacts or an explicit draft status, runtime and test requirements, synthetic examples, tests, OpenAPI, Postman, .NET client and sample, database design and KPI guide. Include README, backend integration, data contract, feature specification, model card, limitations and validation report.
2. `DECIVA_Customer_Churn_Database_Design.zip` containing the same database design, ERD, SQL examples and **the same KPI guide** for immediate backend planning.
3. `COMPLETION_REPORT.md` with paths, changes, evidence, actual test counts, unresolved risks, backend tasks and next decisions. Keep reproducible evaluation scripts and detailed diagnostics in development.

Exclude real customer records, raw datasets, private paths, credentials, notebooks, caches and virtual environments from the handoff ZIPs. Extract both ZIPs into clean directories. Check links, matching KPI guides and schema consistency. Start and test the extracted API independently of the original workspace. Verify the earlier source files remain intact.

Finish with separate PASS, FAIL or BLOCKED results for feature processing, real inference, Flask API, .NET integration, tenant isolation, database design, KPI documentation, leakage review, predictive validity, bias assessment and clean ZIP installation. Give me a clear recommendation on what can be sent now. Only claim checks you actually ran. Start the audit now and continue through implementation.
