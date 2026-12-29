# The model file

`churn_model.joblib` is installed. **It is a regenerated file, not the original.** The original stayed on the PC where the notebook was first run and was not found.

| | |
|---|---|
| Created | 2026-12-29 23:22:25 UTC |
| How | The notebook's own cells, unchanged: same data, inputs, dates, seeds, candidates, probability scaling and threshold |
| Versions | Python 3.13.15, xgboost 3.4.1, scikit-learn 1.10.0, numpy 2.5.5, pandas 3.1.2, scipy 1.18.1, joblib 1.6.0, duckdb 2.0.1 |
| Trained on | NVIDIA graphics card, like the original. The service scores on the processor |
| SHA-256 | `f8138c654623baffd73ed4d83276c1bdc4cbfa4ed736dd31099a637567abed6a` |

## Is it the same model?

Every result that the original run saved is reproduced:

| Compared | Difference |
|---|---|
| 14 test measures and thresholds in `evaluation_metrics.json` | 0, to the last digit |
| Confusion matrix of 150,000 test customers | 0 customers |
| Accuracy and number of trees of all 8 candidate models on the validation data | 0 |
| Importance of the 80 inputs | Gain: 0. Permutation importance: below 0.00000001 |
| 10 customer scores and 1 test score still visible in the notebook | 0, to 6 decimals |

The original run recorded only its Python (3.14.6) and XGBoost (3.4.1) versions. XGBoost is the same. The other versions could not be compared.

`manifest.json` holds the hash, the 80 inputs in order, the thresholds and this origin. The service refuses a file that does not match it.
`install_model.py` installs another file after the same checks.
