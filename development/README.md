# Development folder

Not part of the handoff. Only `regenerate_model.py` trains, with the notebook's own unchanged cells.

| File | Purpose |
|---|---|
| `regenerate_model.py`, `compare_regenerated.py` | Built the installed model file, and compared it with everything the original run saved |
| `export_model_from_training_pc.py` | Only if the original file turns up on the first training PC: packs it with hashes and versions |
| `evaluation/notebook_reference.py` | Runs the notebook's own loader and feature code, without its training cells |
| `evaluation/export_reference_features.py`, `check_parity.py` | Feature parity |
| `evaluation/make_extract.py`, `check_cutoff.py` | Cut-off test on real data |
| `evaluation/audit_data.py` | Reproduces the splits, measures profile leakage, baselines |
| `evaluation/cohort_prevalence.py` | Real churn rate by customer group |
| `evaluation/evaluate_model.py` | Accuracy, calibration, cohorts, parity of scores. |
| `evaluation/check_sql.py` | Checks the reference SQL and all KPI examples |
| `evaluation/load_test.py` | Full-size HTTP run |
| `MODEL_AUDIT.md` | **Leakage, accuracy and bias in detail** |
| `build_pdfs.py`, `build_packages.py` | Builds the PDFs and ZIPs, then installs and tests the ZIPs in clean folders |
| `reports/` | Results as JSON |

## Repeat the checks

Put the datasets in `data/` first ([how](../data/README.md)). `$W` is a work folder outside the project with 6 GB free. Commands run from the project root.
`.venv` needs `DECIVA_Customer_Churn_API/requirements-test.txt` plus `psutil`, `sqlglot` and `markdown`. Step 1 needs `requirements-notebook.txt`.

```powershell
$P = ".venv\Scripts\python"; $E = "development\evaluation"

# 1. Regenerate (about 8 minutes with an NVIDIA graphics card) and compare
& $P development\regenerate_model.py --out $W\regen
& $P development\compare_regenerated.py --run $W\regen --out development\reports\regenerated_model_comparison.json

# 2. Does the service give the notebook's scores? Expected: "passed": true
& $P $E\make_extract.py --as-of 2020-09-22 --out $W\h0922.csv
& $P $E\evaluate_model.py parity --history $W\h0922.csv --as-of 2020-09-22 --reported $W\regen\customer_churn_predictions.csv --out development\reports\score_parity.json

# 3. Test result (expected: 10867, 66272, 660, 72201), calibration and customer groups
& $P $E\export_reference_features.py --cache $W\regen --as-of 2020-06-24 --limit 150000 --seed 242 --out $W\test.parquet
& $P $E\make_extract.py --as-of 2020-06-24 --future real --out $W\h0624.csv
& $P $E\evaluate_model.py accuracy --history $W\h0624.csv --as-of 2020-06-24 --sample $W\test.parquet --out development\reports\model_evaluation.json

# 4. Build both ZIPs, then install and test them in clean folders
& $P development\build_packages.py
```

The full audit and the remediation plan, which needs approval, are in [MODEL_AUDIT.md](MODEL_AUDIT.md).
