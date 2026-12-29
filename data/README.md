# Datasets

Git ignores everything in this folder except this file. Get `data.zip` from the link in the main [README](../README.md) and extract it in the project folder.

| File | Size | Needed for | SHA-256 |
|---|---|---|---|
| `transactions_cleaned.csv` | 4.46 GB | Sales. Required | `d945a526a524243434afffc833d2abbcaf52a52f886ada43f0d4c254eb021ddf` |
| `customers_cleaned.csv` | 220 MB | Customer profiles. Required for the 80-feature model | `3966782c8c15ee5212848bc186e2af196a2b10a7c32a3712937bdbafc9a4c1f1` |
| `articles_cleaned.csv` | 37 MB | Products. Required | `da1fd11fa097736537bb760d944cdf23b7c83ec6e65020deefddb0c9af1c5ebb` |
| `customer_features.csv` | 886 MB | Optional. The notebook only prints its column names | `0b0870462e835aaa0631be324e3510666fe36db871e2cf1f6849ea49ee879102` |

Check a file in PowerShell: `Get-FileHash data\transactions_cleaned.csv`
