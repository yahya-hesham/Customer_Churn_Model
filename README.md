# Customer Churn Prediction (H&M data)

The notebook trains an XGBoost model that estimates, for each recently active customer, the probability of making no purchase in the next 90 days.
The trained model is served by a Flask API in [DECIVA_Customer_Churn_API/](DECIVA_Customer_Churn_API/README.md).

## Start (Windows PowerShell)

You need Python 3.13, about 10 GB of free disk space and 16 GB of memory.

**1. Clone the project.**

```powershell
git clone <REPOSITORY LINK>
cd <REPOSITORY FOLDER>
```

**2. Download the data.** GitHub does not accept files this large. Get `data.zip` from Google Drive: **<GOOGLE DRIVE LINK>**

**3. Extract it into the project folder.** Put `data.zip` in the project folder and run:

```powershell
tar -xf data.zip
```

It should look like this (check that you did not get `data\data\`):

```
data\articles_cleaned.csv
data\customer_features.csv
data\customers_cleaned.csv
data\transactions_cleaned.csv
```

**4. Install the packages.**

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-notebook.txt
```

**5. Open `Customer_Churn_Prediction_XGB_V3.ipynb`** in VS Code, choose the kernel `.venv` and run the cells from top to bottom. There is no path to change.

## Good to know

- **You do not have to run the notebook to use the model.** The trained file is in `DECIVA_Customer_Churn_API/model/`.
- A full run trains 14 models. It took about 30 minutes on a PC with an NVIDIA graphics card. Without one it works too, but takes much longer and gives slightly different numbers.
- A full run overwrites the saved results in `churn_outputs_v3/`. To get them back: `git restore churn_outputs_v3`
- `customer_churn_predictions.csv` has one row per real customer. Git ignores it. Do not upload it.

## Folders

| Folder | Content |
|---|---|
| `data/` | The datasets, only on your computer. [Details](data/README.md) |
| `churn_outputs_v3/` | Results of the original training run |
| `DECIVA_Customer_Churn_API/` | Flask service, C# client, database design, KPI guide |
| `development/` | Model audit, evaluation scripts, package builder |
| `deliverables/` | The two ZIP files for the backend team, and the report |
