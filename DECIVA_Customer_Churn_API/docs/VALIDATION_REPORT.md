# Validation report

30 December 2026, Windows 11, Python 3.13, .NET SDK 11 (projects target .NET 8). **Software and model are judged separately.**

| Area | Result | Why |
|---|---|---|
| Feature processing | **PASS** | Identical to the notebook on real data |
| Real inference | **PASS** | Same scores as the notebook for all 740,816 customers |
| Flask API | **PASS** | With the synthetic test model and with the real one |
| .NET integration | **PASS** | Against a live Flask process, with both models |
| Tenant isolation | **PASS** in the service and client | Database rules are a design, not tested on SQL Server |
| Database design | **PASS** as a design | SQL parsed, queries run in DuckDB. Not run on SQL Server |
| KPI documentation | **PASS** | All example numbers recalculated by the queries |
| Leakage review | **FAIL** | Undated customer profile fields were used for past dates. Still open |
| Predictive validity | **PASS** for the reported test, **BLOCKED** for new data | The test result is reproduced exactly. No unused test period exists |
| Bias assessment | **PASS**: done, with findings | Scores are too high for some groups. See section 3 |
| Clean ZIP installation | **PASS** | Extracted, installed and tested outside the project |

The model file is **regenerated, not the original**. How closely it matches: [model/README.md](../model/README.md).

## 1. Reported earlier, now reproduced

The installed model was applied to the notebook's 150,000 test customers (2020-06-24), with inputs calculated by this service.

| | Reported | Reproduced |
|---|---|---|
| ROC-AUC, average precision, Brier | 0.7706, 0.7376, 0.1958 | Equal (differences below 0.00000001) |
| Confusion matrix | 10,867 / 66,272 / 660 / 72,201 | Equal |

## 2. Reproduced independently, on the real H&M history

31,788,324 sales lines, 1,362,281 buyers, 2018-09-20 to 2020-09-22.

| Check | Result |
|---|---|
| Row counts and data quality figures of the notebook | Equal |
| Number of churners in all 8 dated samples (6 training, validation, test) | **Equal in all 8** |
| 80 inputs for 740,816 customers at 2020-09-22, service against original notebook code | 59,265,280 values, **0 differences** |
| Scores of the same customers, service (processor) against notebook (graphics card) | Largest difference 0.0000011. **No customer changes risk level** |
| Inputs for the same date with later sales absent, present, and altered (719,992 customers, 3,805,601 later rows) | 57,599,360 values, **0 differences** |
| Do later sales change the *label*? | Yes, as they must: 348,818 churners with complete outcomes. Without the later sales, all 719,992 would wrongly look churned |

**All 719,992 eligible customers at 2020-06-24,** not only the sample:

| Measure | Model at 0.165 | Everyone "retained" |
|---|---|---|
| Accuracy / precision / recall / F1 | 55.4% / 52.1% / 99.1% / 68.3% | 51.6% / none / 0% / 0% |
| False alarms among loyal customers / missed churners | 85.7% / 0.9% | 0% / 100% |

| Customers contacted | Churners among them: model | "Longest since last purchase" rule | Everybody |
|---|---|---|---|
| 5% | 86.2% | 68.8% | 48.4% |
| 10% | 83.0% | 67.3% | 48.4% |
| 20% | 78.6% | 65.1% | 48.4% |

These customers include people who were also in the training data at earlier dates. Their outcomes at this date were not.

## 3. Calibration and bias, all 719,992 customers

**Average score 51.4%, real churn 48.4%:** 3.0 points too high. The "too high by" values below are exact to about 0.5 points (95% interval).

| Group | Customers | Real churn | Score too high by | False alarms at 0.165 | Share of the group in the top 10% | Churners among those |
|---|---|---|---|---|---|---|
| Age up to 25 | 234,152 | 47.8% | 4.3 points | 88% | 10% | 82% |
| Age 26–35 | 195,643 | 46.1% | 3.1 | 85% | 6% | 83% |
| Age 36–50 | 143,318 | 49.4% | 2.4 | 84% | 11% | 83% |
| Age over 50 | 142,638 | 51.4% | 1.4 | 84% | 13% | 85% |
| Store only | 141,230 | 47.7% | **7.8** | 98% | 3% | 84% |
| Online only | 406,389 | 59.6% | 0.0 | 92% | 17% | 83% |
| Store and online | 172,373 | 22.9% | **6.1** | 72% | 0% | 46 customers |
| `ACTIVE` | 695,806 | 47.3% | 3.1 | 86% | 8% | 81% |
| `PRE-CREATE` | 22,917 | 83.8% | −1.3 | 99% | **83%** | 88% |
| 1 shopping day | 309,388 | 69.2% | 1.1 | 100% | 22% | 83% |
| 7 or more shopping days | 58,734 | 6.8% | 3.9 | 15% | 0% | none selected |

- **At the model's threshold, every customer with up to 3 shopping days is flagged.** Among loyal customers with 7 or more, it misses 64% of those who leave.
- **The top 10% is almost only one-time buyers** (95%), and 26% of it are `PRE-CREATE` customers, the group with the leakage question.
- Precision is similar in all age groups, but people aged 26 to 35 are selected half as often as those over 50. This is a description, not a proof of fairness.
- Not shown: 4,241 customers without an age, and very small groups.

## 4. Software tests

| Test | Result |
|---|---|
| Python: data rules, boundaries, future rows, hand-calculated inputs, API, keys, organizations, retries, parallel runs, crash recovery, retention, limits, damaged models, documents | 63 passed with the synthetic model, 63 passed with the real model |
| C#: live service, resume after interruption, rejected data keeps the old result, damaged results refused | 19 passed with the synthetic model, 18 with the real one (one test needs the synthetic model) |
| C# sample program | Runs from export to activated result, with both models |
| Postman collection | All 9 requests answered as expected, replayed by a script (not in Postman itself) |
| SQL: 11 tables, 13 foreign keys, 8 KPI queries, exports, outcomes | Parsed and calculated in DuckDB; every KPI equals the hand calculation |
| Full-size run over HTTP with the real model: 1,085 MB of CSV, sent as 279 MB gzip | 740,816 customers in 83 seconds, 3.4 GB peak memory |

## 5. Leakage review

| Finding | Severity | Affected | Evidence |
|---|---|---|---|
| Club status, news settings and age come from one undated table, saved at the end of the data, but were used for dates from 2019-07-30 on | **High** | All 2.1 million training rows and all validation and test rows | Club status is the most important input. At equal recency and shopping days, `PRE-CREATE` customers churned 16 to 22 points more often than `ACTIVE` ones on every date. This fits leakage but does not prove it |
| The 2020-06-24 test customers were used to compare four model generations | Medium | 150,000 test rows | Fixed results of Trials 1 to 3 in notebook cell 23 |
| `is_dominant_postal_code` is always missing | Low (defect) | All rows | `True` cannot be read as a number. Importance and gain are exactly 0 |
| Lists of the biggest index and product groups were taken from the whole history, test period included | Low | 11 inputs | Notebook cell 9. Only names were chosen, not outcomes |
| Training dates are 30 days apart with 90-day outcomes, so outcomes overlap | None for the test, but the 2.1 million rows are only 814,250 customers | Training | All training outcomes end on 2020-03-26, the validation date |
| Future sales in inputs, threshold tuned on the test, fitting before splitting | **Not found** | | Code review and the cut-off test above |

**How much does the model lean on the suspected fields?** With club status and both news settings hidden, the same model falls from 0.770 to 0.753 ROC-AUC and from 0.736 to 0.702 average precision.
A model trained without them could recover part of that: the notebook gained only 0.003 and 0.014 when it added them together with other inputs. Only training without them can settle it.

## 6. Not checked

New dates after 2020-09-22, SQL Server, Postman's own program, Linux.
