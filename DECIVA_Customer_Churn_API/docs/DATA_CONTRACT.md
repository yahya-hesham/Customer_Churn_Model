# Data contract

Three files in, two files out. All files: CSV, UTF-8, comma-separated, first line is the header, `"` for quoting. Gzip is accepted and recommended.
Header names are not case-sensitive, their order is free, and other columns are ignored. An empty field means "no value".

**One request = one organization and one date.**

| Form field | Rule |
|---|---|
| `as_of_date` | `YYYY-MM-DD`. The last day that counts. Its sales must be complete. |
| `history_start` | `YYYY-MM-DD`. The first day the transactions file covers. At most `as_of_date` minus 179 days. |

Dates are calendar days in the organization's own time zone. The service does no time zone conversion.

## transactions.csv

**All sales of all customers** in the 180 days ending at `as_of_date`. Never send only some customers: the average price of each article is calculated
over the whole file, so leaving customers out changes the scores of the others.

| Column | Type | Empty? | Rule |
|---|---|---|---|
| `customer_id` | text, up to 128 characters | allowed | Opaque. `00123` and `123` are different customers. Rows without it (anonymous sales) are left out and counted |
| `transaction_date` (or `t_dat`) | `YYYY-MM-DD` | no | Without time |
| `article_id` | text | no | Must be written exactly as in products.csv |
| `price` | decimal, 0 or more | no | Price of **one** unit, in the unit used in training (see below) |
| `sales_channel_id` | integer | no | 1 = store, 2 = online |
| `quantity` | integer 1 to 1000 | = 1 | Optional column. 3 units count like 3 lines, as in the training data |
| `transaction_line_id` | text | allowed | Optional column, recommended. A repeated ID with equal contents is counted once |

```csv
transaction_line_id,customer_id,transaction_date,article_id,price,sales_channel_id,quantity
L000001,00000017,2020-09-22,0100000003,0.033881,2,1
```

- **Leave out** cancelled orders and return lines. The training data has no returns, so the original purchase still counts. A negative price or quantity rejects the run.
- **Repeated purchases are normal.** Without `transaction_line_id`, equal lines are all counted. The service cannot tell a double import from two units: the backend must prevent double imports.
- **Price unit.** H&M published scaled prices between 0 and 0.592, not money. The model learned those numbers. Real currency amounts are rejected with `PRICE_UNIT_MISMATCH`.

## customers.csv

All customers of the organization, one row each, including those without purchases.

| Column | Type | Empty means | Values |
|---|---|---|---|
| `customer_id` | text | not allowed | Same text as in transactions.csv |
| `age` | number | unknown | 10 to 100; others count as unknown |
| `fn` | 0/1 or true/false | 0 | Receives fashion news |
| `active` | 0/1 or true/false | 0 | Active for communication |
| `club_member_status` | text | unknown | `ACTIVE`, `PRE-CREATE`, `LEFT CLUB` |
| `fashion_news_frequency` | text | unknown | `NONE`, `Monthly`, `Regularly` |

```csv
customer_id,age,fn,active,club_member_status,fashion_news_frequency
00000017,34,1,1,ACTIVE,Regularly
```

Do not send names, e-mail addresses or postal codes. The service does not need them.

## products.csv

One row per article. Every article sold in the 180 days should be present.

| Column | Type | Empty? |
|---|---|---|
| `article_id` | text | no |
| `product_type_no`, `graphical_appearance_no`, `colour_group_code`, `department_no`, `index_group_no`, `garment_group_no` | integer | allowed |
| `product_group_name` | text | allowed. H&M's 19 group names, for example `Garment Upper body` |

```csv
article_id,product_type_no,product_group_name,graphical_appearance_no,colour_group_code,department_no,index_group_no,garment_group_no
0100000003,253,Garment Upper body,1010016,9,1676,1,1002
```

## What the service checks

**The run fails and nothing is scored** (`status: failed`, `error.code`):

| Code | Reason |
|---|---|
| `INVALID_TRANSACTIONS`, `INVALID_CUSTOMERS`, `INVALID_PRODUCTS` | A row has an impossible or missing value. `details` has the counts and up to 3 example values |
| `MISSING_COLUMN`, `DUPLICATE_COLUMN`, `MALFORMED_CSV`, `EMPTY_FILE` | The file does not match this contract |
| `INVALID_ENCODING`, `CORRUPT_FILE`, `FILE_TOO_LARGE` | Not UTF-8, damaged gzip, or more than 8 GB unpacked |
| `DUPLICATE_CUSTOMER`, `DUPLICATE_PRODUCT` | A key is repeated |
| `CONFLICTING_LINE_ID` | One `transaction_line_id` with different contents |
| `HISTORY_TOO_SHORT` | `history_start` is later than `as_of_date` minus 179 days |
| `DATA_STALE` | The newest sale is more than 14 days older than `as_of_date`. Missing imports would look like churn |
| `PRICE_UNIT_MISMATCH` | The median price is above 0.592 |
| `PRODUCTS_DO_NOT_MATCH` | Fewer than half of the sold units have a product row. Usually lost leading zeros |
| `NO_ELIGIBLE_CUSTOMERS` | Nobody bought anything in the 180 days |

A wrong date or price rejects the whole run on purpose. Dropping the row would make that customer look less active and raise the score.

**The run continues with a warning** (`warnings[]`, with a count): `FUTURE_ROWS_IGNORED`, `ANONYMOUS_ROWS_EXCLUDED`, `DUPLICATE_LINES_REMOVED`,
`NEWEST_SALE_BEFORE_AS_OF`, `HISTORY_GAP` (7 or more days in a row without any sale), `UNKNOWN_ARTICLES`, `UNSEEN_PRODUCT_GROUP`, `UNSEEN_CATEGORY`, `UNSEEN_SALES_CHANNEL`,
`AGE_OUT_OF_RANGE`, `PRICE_ABOVE_TRAINING_RANGE`, `CUSTOMERS_WITHOUT_PROFILE`, `AS_OF_INSIDE_TRAINING_PERIOD`, `AS_OF_AFTER_VALIDATED_PERIOD`.
Store them with the run and show them to an administrator.

**Sales after `as_of_date`** are removed before any calculation. They cannot change a score.

## Who is scored

A customer is scored with **at least one purchase in the 180 days ending at `as_of_date`**. One purchase is enough. Everyone else is in `exclusions.csv`:

| Reason | Meaning |
|---|---|
| `NO_PURCHASE_IN_LAST_180_DAYS` | Bought before, but not in the window. Only visible when the export contains older sales |
| `NO_PURCHASE_ON_OR_BEFORE_AS_OF` | No sale in the file: never bought, or bought before `history_start` |

Show them as "not scored". **Never as low risk**: many are already inactive.

## predictions.csv

| Column | Meaning |
|---|---|
| `organization_id`, `run_id`, `as_of_date` | The run this row belongs to |
| `customer_id` | As received. Unique in the file |
| `horizon_days` | 90 |
| `churn_probability` | 0 to 1, 8 decimals. Estimated probability of no purchase in the 90 days after `as_of_date` |
| `predicted_churn` | 1 when the probability is at least the model's decision threshold (0.16496). About 92% of customers in the reported test: do not use it as a contact list |
| `risk_tier` | The model's own `High` (from 0.16496), `Medium` (from 0.08248), `Low`. Not a business priority, see the [KPI guide](../database_design/CHURN_KPIS_FOR_BACKEND.md) |
| `model_version`, `threshold_version` | Compare scores only between runs where both are equal |

`exclusions.csv` has `customer_id` and `reason`.
