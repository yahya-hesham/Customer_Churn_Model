# Model card: churn_v3_xgb_full

**Status: not approved for business use,** because of the open leakage question and the threshold. The software may be integrated. The model file was [regenerated](../model/README.md) and reproduces all results below.

## What it predicts

| | |
|---|---|
| One prediction | One customer of one company at the end of one day |
| Question | Will this customer make **no purchase in the next 90 days**? |
| Positive class (1) | No purchase in those 90 days. The score is the probability of this class |
| Eligible | At least 1 purchase in the 180 days ending at the as-of date |
| Kind of target | **Future inactivity** of recently active customers. Not account closure, and not "is already inactive" |
| Time zone | None. The data has calendar dates only |
| Returns, cancellations | Do not exist in the training data. Any recorded sale counts as a purchase |

**Dated example.** As-of date 2020-09-22:

| Period | First day (included) | Last day (included) |
|---|---|---|
| History used | 2020-03-27 | 2020-09-22 |
| "Last 30 days" in the inputs | 2020-08-24 | 2020-09-22 |
| Outcome | 2020-09-23 | 2020-12-21 |

A purchase on 2020-09-22 is history. A purchase on 2020-12-21 means "retained". A first purchase on 2020-12-22 is too late: the customer counts as churned.

## The model

XGBoost classifier (822 trees kept, depth 6, learning rate 0.03) on 80 inputs, followed by Platt scaling (a logistic regression on the log-odds).

| Step | Data |
|---|---|
| Training | 6 dates from 2019-07-30 to 2019-12-27, 30 days apart, 350,000 customers each |
| Choice of model, number of trees | 75,000 customers at 2020-03-26 |
| Probability scaling | 37,500 other customers at 2020-03-26 |
| Threshold | 37,500 other customers at 2020-03-26 |
| Test | 150,000 customers at 2020-06-24 |

**Threshold 0.16496** maximizes F2, a measure in which missing a churner weighs much more than a false alarm. **0.08248 is simply half of it** and has no evidence behind it.

## Results (reported by the notebook, reproduced here)

Test date 2020-06-24, 150,000 customers, 48.6% churned.

| Measure | Model at 0.165 | Reference at 0.50 | Simple rule* | Everyone "retained" |
|---|---|---|---|---|
| Accuracy | 55.4% | 70.0% | 62.3% | 51.4% |
| Precision | 52.1% | 66.5% | 62.7% | none |
| Recall | 99.1% | 77.0% | 55.5% | 0% |
| F1 | 68.3% | 71.4% | 58.9% | 0% |
| ROC-AUC | 0.771 | 0.771 | 0.658 | 0.5 |
| Average precision (PR-AUC) | 0.738 | 0.738 | 0.613 | 0.486 |
| Churners among the top 10% | 83.1% | 83.1% | 67.3% | 48.6% |

*Churn if the last purchase is at least 58 days ago; limit chosen on 2020-03-26. This column was **calculated here** on the same customers.
Average precision adds up precision times the gain in recall over all thresholds.

Confusion matrix at 0.165: 72,201 churners found, 660 missed, 66,272 false alarms, 10,867 correctly left alone.

**What this means**

- **The ranking is useful.** Contacting the 10% with the highest scores would reach 83% churners. The simple rule reaches 67%.
- **The threshold is not.** It flags 92% of customers, and 52% of them churn. Contacting everybody gives 49%. Choose customers by rank and budget instead.
- A false alarm costs a needless offer. A missed churner is a lost chance. The company must put a value on both before anyone fixes a limit.

## Can the score be called a probability?

**Only roughly.** Checked on all 719,992 eligible customers at 2020-06-24:

| Score | Customers | Average score | Really churned |
|---|---|---|---|
| 0.0 to 0.2 | 74,715 | 11.6% | 7.5% |
| 0.2 to 0.4 | 144,265 | 30.7% | 25.0% |
| 0.4 to 0.6 | 190,516 | 50.1% | 45.8% |
| 0.6 to 0.8 | 273,863 | 69.8% | 68.7% |
| 0.8 to 1.0 | 36,633 | 84.2% | 86.1% |
| **All** | **719,992** | **51.4%** | **48.4%** |

The order is right, but low and medium scores are 4 to 6 points too high, and store-only customers 8 points. Use the score as a **ranking**, and do not show the expected number of churners.

Known weaknesses are in [LIMITATIONS.md](LIMITATIONS.md).
