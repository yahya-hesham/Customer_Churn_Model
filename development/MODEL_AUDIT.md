# Model audit: leakage, accuracy, bias

27 December 2026, updated 30 December 2026. Model `churn_v3_xgb_full` from `Customer_Churn_Prediction_XGB_V3.ipynb`. The model file was **regenerated** with the notebook's own cells, because the original was not found. Its design was not changed.

**Verdict: not approved for business use.** One serious leakage risk is open, the threshold flags 92% of customers, and no untouched test period exists. The software is ready; the model is not.

## 1. Reported earlier (notebook output). Reproduced exactly on 30 December

Test date 2020-06-24, 150,000 customers, 72,861 churned.

| | At the model's threshold 0.16496 | At 0.50 |
|---|---|---|
| Confusion | 10,867 true negatives, 66,272 false positives, 660 false negatives, 72,201 true positives | not saved |
| Accuracy / precision / recall / F1 | 0.554 / 0.521 / 0.991 / 0.683 | 0.700 / 0.665 / 0.770 / 0.714 |
| False-positive rate / false-negative rate | 0.859 / 0.009 | not saved |

ROC-AUC 0.7706. Average precision 0.7376. Brier 0.1958 (0.1961 before scaling). Lift in the top 10%: 1.71.
F1 and the two error rates were calculated here from the notebook's own figures.

## 2. Reproduced independently (real data)

| Check | Result | Evidence |
|---|---|---|
| Churners in all 8 dated samples | Equal to the notebook in all 8 | `reports/data_audit.json` |
| 80 inputs, 740,816 customers at 2020-09-22 | 59,265,280 values, 0 differences | `reports/feature_parity_2020-09-22.json` |
| Inputs at 2020-06-24 with 3,805,601 later sales absent, present, altered | 57,599,360 values, 0 differences | `reports/cutoff_regression.json` |
| Outcome at 2020-06-24 with and without the later sales | 348,818 against 719,992 churners: the outcome does depend on them | same file |
| Regenerated model against all saved results of the original run | Equal: 14 test values, confusion matrix, 8 candidates, input importance, 11 single scores | `reports/regenerated_model_comparison.json` |
| Section 1, with inputs from the service | Equal | `reports/model_evaluation.json` |
| Service scores against the notebook's, 740,816 customers | Largest difference 0.0000011, no customer changes risk level | `reports/score_parity.json` |
| Majority baseline on the test sample | Accuracy 0.514 | `reports/data_audit.json` |
| Rule "last purchase at least 58 days ago", limit chosen on 2020-03-26 | Accuracy 0.623, precision 0.627, recall 0.555, F1 0.589, ROC-AUC 0.658, average precision 0.613, top-10% precision 0.673 | same file |

The cut-off test covers the **inputs** of the real model. Its **predictions** follow from the inputs, but could only be compared with the synthetic test model.

## 3. Exploratory

**Profile fields and churn.** Gap in churn between customers with equal recency and equal number of shopping days, all eligible customers:

| Date | `PRE-CREATE` customers | Their churn | `ACTIVE` churn | Gap when matched |
|---|---|---|---|---|
| 2019-07-30 | 36,656 | 84.8% | 48.2% | 18.4 points |
| 2019-08-29 | 33,932 | 84.3% | 47.9% | 18.6 |
| 2019-09-28 | 31,620 | 84.3% | 46.0% | 20.6 |
| 2019-10-28 | 30,101 | 85.4% | 47.0% | 20.9 |
| 2019-11-27 | 29,027 | 86.3% | 46.8% | 22.4 |
| 2019-12-27 | 26,958 | 86.8% | 50.6% | 19.2 |
| 2020-03-26 | 22,232 | 80.5% | 49.3% | 16.3 |
| 2020-06-24 | 22,917 | 83.8% | 47.3% | 21.7 |

The two news settings show gaps of 3 to 8 points.

**Real churn by group, test sample.** This describes customers, not the model's errors. Plus or minus is a 95% interval. Source: `reports/cohort_prevalence.json`.

| Group | Churn rate (customers) |
|---|---|
| Shopping days in 180 days | 1: 69.3% ± 0.4 (64,746). 2–3: 44.6% ± 0.4 (49,291). 4–6: 21.6% ± 0.5 (23,801). 7+: 7.0% ± 0.5 (12,162) |
| Days since last purchase | 0–30: 33.6% ± 0.4 (62,357). 31–60: 50.3% ± 0.6 (25,519). 61–90: 61.7% ± 0.7 (21,011). 91–179: 63.5% ± 0.5 (41,113) |
| Days since first purchase in the window | 0–30: 59.1% ± 0.7 (17,616). 31–90: 61.8% ± 0.5 (35,641). 91–150: 47.9% ± 0.4 (51,173). 151–179: 34.9% ± 0.4 (45,570) |
| Channel | Both: 22.8% ± 0.4 (35,485). Online: 59.7% ± 0.3 (85,057). Store: 47.5% ± 0.6 (29,458) |
| Age | Up to 25: 48.0% ± 0.4 (48,615). 26–35: 46.2% ± 0.5 (40,812). 36–50: 49.2% ± 0.6 (29,902). 51+: 51.7% ± 0.6 (29,775). Missing: 65.6% ± 3.1 (896, sparse) |
| Club status | `ACTIVE`: 47.4% ± 0.3 (145,001). `PRE-CREATE`: 84.6% ± 1.0 (4,752). `LEFT CLUB`: 28 customers, too few. Missing: 219 customers, sparse |

Real churn differs little between known age groups (46% to 52%). If the model's error rates differ much more than that by age, it needs an explanation. That check is ready but BLOCKED.

## 4. Leakage findings

| # | Finding | Severity | Affected | Evidence | Proposed fix |
|---|---|---|---|---|---|
| 1 | Club status, both news settings and age come from one undated table, saved at the end of the data | **High, unproven** | 5 inputs; all 2,100,000 training, 150,000 validation and 150,000 test rows | Section 3. `club_member_status_code` ranks first in the notebook's permutation importance (0.0145; second place 0.0085) | Dated values, or remove them and retrain |
| 2 | The test customers were used to compare four model generations and in a robustness check | Medium | 150,000 test rows | Notebook cells 23 and 25 | A new period, used once |
| 3 | `is_dominant_postal_code` is always missing | Low, defect | All rows | `True`/`False` was cast to a number. Importance and gain are 0 | Remove at the next training |
| 4 | Names of the largest index and product groups were chosen on the whole history | Low | 11 inputs | Notebook cell 9. No outcomes are involved | Choose them on training dates |
| 5 | The table of product group numbers was not saved with the model | Low, reproducibility | 6 inputs | Rebuilt from the article file; matches the feature names | Save it with the model |

**Checked and clean**

- *Later purchases in inputs:* every sales input uses D−179 to D only (cut-off test, and the [feature list](../DECIVA_Customer_Churn_API/docs/FEATURE_SPECIFICATION.md) gives the source of each).
- *Outcomes known before evaluation:* the last training outcome ends 2020-03-26, the validation date. Validation outcomes end 2020-06-24, the test date.
- *Fitting before splitting:* no scaler, filling or resampling is fitted. Probability scaling and threshold use separate validation customers.
- *Threshold:* chosen on validation, not on the test.
- *Unfinished outcomes:* the last dated sample ends 2020-09-22, the last day of the data, so none is cut off.
- *Repeated customers:* 2,100,000 training rows are 814,250 customers, and outcomes of neighbouring dates overlap (30-day steps, 90-day outcomes). This makes the training data less varied than its size suggests,
  but leaks nothing. 99,055 of the 150,000 test customers are also in training, as in real use: the model gets no ID.

**Size of finding 1.** Adding 13 inputs, among them four of the five profile inputs (age was there before), raised ROC-AUC by 0.0034 (95% interval 0.0029 to 0.0040) and average precision by 0.0138 (0.0124 to 0.0156)
on the test customers. The notebook did not separate profile inputs from the purchase inputs added at the same time. The effect on the *overall* result therefore looks small. For the 3% of customers with
`PRE-CREATE` it can be large. Only training without these fields can settle it.

**How much the model leans on these fields.** The same model with club status and both news settings hidden, all 719,992 customers: ROC-AUC 0.770 → 0.753, average precision 0.736 → 0.702. This is a larger drop than the
notebook's gain suggests, because a model trained without the fields could partly replace them. **It matters for the recommended use:** `PRE-CREATE` customers are 3% of all customers but 26% of the top 10%
(19,000 of 71,999). Without them, 81% of the selected `ACTIVE` customers churned, still more than the simple rule's 67%.

## 5. Calibration and bias (done on 30 December)

The full table is in the [validation report](../DECIVA_Customer_Churn_API/docs/VALIDATION_REPORT.md), all numbers with intervals in `reports/model_evaluation.json`.

| Finding | Severity | Proposed fix |
|---|---|---|
| Average score 51.4%, real churn 48.4% | Medium | Recalibrate on a newer date. Needs approval |
| Store-only customers 7.8 points too high, customers of both channels 6.1, online-only 0.0 | Medium | Same, then check per channel |
| At 0.165 every customer with up to 3 shopping days is flagged. Among those with 7 or more, 64% of the churners are missed | High for the use of `predicted_churn` | Do not use the threshold. Select by rank |
| 95% of the top 10% bought on one day only. Loyal customers are never selected | Medium, business question | Decide whether separate lists per customer type are wanted |
| Ages 26–35 are selected half as often as over 50 (6% and 13%), with similar precision (83% and 85%) | Low, watch | Retrain with and without age, compare |

## 6. No valid untouched test

Outcomes need 90 days after the date, and the sales end on 2020-09-22, so 2020-06-24 is the last usable date, and it has been used. Earlier dates lie in the training period.
Missing: H&M sales after 2020-09-22, or customers set aside before any further experiment (weaker, because it is the same period).

## 7. False alarms and missed churners

At 0.165 the model flags 92% of customers and misses 1% of churners, which is close to contacting everybody. At 0.50 it misses 23% of churners and one contact in three is wasted.
With a budget for 10% of customers, the precision is 83%, against 67% for the simple rule. **Rank and budget are the sensible way to use this model**, not its threshold.

## 8. Remediation plan (steps 3 to 6 need approval and have not been started)

| Step | What | Trains a model? |
|---|---|---|
| 1 | Model file and acceptance checks | **Done**: regenerated with your approval, same design |
| 2 | Blocked parts of this audit | **Done** |
| 3 | Agree on the outreach budget and choose the limit on validation customers | No |
| 4 | Retrain with the same dates and settings without the four end-of-data settings and the postal code flag. Age: replace by birth year, or remove | **Yes** |
| 5 | Compare with the current model on validation. If the results are about equal, prefer the clean model | No |
| 6 | One final test on a new period | No |
