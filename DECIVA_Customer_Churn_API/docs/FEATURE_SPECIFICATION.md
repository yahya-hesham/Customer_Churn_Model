# Feature specification: the 80 model inputs

The service calculates all of them. The backend sends exports only.

- **D** is `as_of_date`. All inputs use sales from D−179 to D, both included, and nothing later.
- "Last N days" means after D−N up to D: N days including D. For D = 2020-09-22, "last 30 days" is 2020-08-24 to 2020-09-22.
- A **line** is one sold unit. A **shopping day** is a day with at least one line. A **gap** is the number of days between two neighbouring shopping days.
- The order below is the order the model expects. Every value is passed as 32-bit float. Infinite values become missing.
- **Missing** means NaN. XGBoost has a learned direction for it. Nothing is filled with averages, scaled or fitted on the incoming data.
- Sources: T = transactions.csv, C = customers.csv, P = products.csv joined by `article_id`.

| # | Name | Source | Formula | Missing when |
|---|---|---|---|---|
| 1 | `recency_days` | T | D minus last shopping day | never |
| 2 | `purchase_frequency` | T | lines | never |
| 3 | `monetary_value` | T | sum of price | never |
| 4 | `average_purchase_price` | T | average price | never |
| 5 | `unique_products_purchased` | T | different articles | never |
| 6 | `active_purchase_days` | T | shopping days | never |
| 7 | `observed_tenure_days` | T | D minus first shopping day in the window (at most 179) | never |
| 8 | `average_records_per_active_day` | T | lines / shopping days | never |
| 9 | `product_diversity_ratio` | T | different articles / lines | never |
| 10 | `average_purchase_gap` | T | average gap | 1 shopping day |
| 11 | `purchase_gap_cv` | T | sample standard deviation of gaps / average gap | fewer than 2 gaps |
| 12 | `purchases_last_30_days` | T | lines in the last 30 days | never |
| 13 | `purchases_last_60_days` | T | lines in the last 60 days | never |
| 14 | `purchases_last_90_days` | T | lines in the last 90 days | never |
| 15 | `spending_last_30_days` | T | sum of price, last 30 days | never |
| 16 | `spending_last_90_days` | T | sum of price, last 90 days | never |
| 17 | `recent_purchase_share` | T | #12 / #2 | never |
| 18 | `weekend_purchase_share` | T | lines on Saturday or Sunday / lines | never |
| 19 | `purchases_last_7_days` | T | lines in the last 7 days | never |
| 20 | `spending_last_7_days` | T | sum of price, last 7 days | never |
| 21 | `previous_30_day_purchases` | T | lines from D−59 to D−30 | never |
| 22 | `purchase_change_30_days` | T | #12 − #21 | never |
| 23 | `active_days_last_30_days` | T | shopping days in the last 30 days | never |
| 24 | `active_days_last_90_days` | T | shopping days in the last 90 days | never |
| 25 | `minimum_purchase_gap` | T | shortest gap | 1 shopping day |
| 26 | `maximum_purchase_gap` | T | longest gap | 1 shopping day |
| 27 | `recency_to_gap_ratio` | T | #1 / #10 | 1 shopping day |
| 28 | `days_overdue` | T | #1 − #10 | 1 shopping day |
| 29 | `channel_2_share` | T | online lines / lines | never |
| 30 | `channel_2_spending_share` | T | online spending / spending | spending is 0 |
| 31 | `is_multi_channel` | T | 1 if more than one channel was used, else 0 | never |
| 32 | `maximum_purchase_price` | T | highest price | never |
| 33 | `purchase_price_cv` | T | sample standard deviation of price / average price | 1 line, or average 0 |
| 34 | `average_relative_price` | T | average of price / average price of that article **over all customers in the file and window** | all such averages are 0 |
| 35 | `relative_price_std` | T | sample standard deviation of the same ratio | fewer than 2 ratios |
| 36 | `customer_age` | C | age from 10 to 100 | empty, outside, or no customer row |
| 37 | `n_product_types` | T, P | different `product_type_no` | never (0) |
| 38 | `n_departments` | T, P | different `department_no` | never (0) |
| 39 | `n_colour_groups` | T, P | different `colour_group_code` | never (0) |
| 40 | `n_product_groups` | T, P | different product groups | never (0) |
| 41 | `n_garment_groups` | T, P | different `garment_group_no` | never (0) |
| 42 | `n_index_groups` | T, P | different `index_group_no` | never (0) |
| 43 | `n_graphical_appearances` | T, P | different `graphical_appearance_no` | never (0) |
| 44 | `product_type_diversity_ratio` | T, P | #37 / lines | never |
| 45 | `department_diversity_ratio` | T, P | #38 / lines | never |
| 46 | `colour_group_diversity_ratio` | T, P | #39 / lines | never |
| 47 | `product_types_last_90_days` | T, P | different product types, last 90 days | never (0) |
| 48 | `departments_last_90_days` | T, P | different departments, last 90 days | never (0) |
| 49 | `product_type_top_share` | T, P | largest share of lines in one product type. Unknown articles form one group | never |
| 50 | `product_type_entropy` | T, P | −Σ share × ln(share) over the same groups | never |
| 51 | `department_top_share` | T, P | as #49, by department | never |
| 52 | `department_entropy` | T, P | as #50, by department | never |
| 53 | `colour_group_top_share` | T, P | as #49, by colour group | never |
| 54 | `colour_group_entropy` | T, P | as #50, by colour group | never |
| 55 | `garment_group_top_share` | T, P | as #49, by garment group | never |
| 56 | `garment_group_entropy` | T, P | as #50, by garment group | never |
| 57 | `index_group_1_share` | T, P | lines with `index_group_no` 1 / lines | never |
| 58 | `index_group_2_share` | T, P | same for 2 | never |
| 59 | `index_group_3_share` | T, P | same for 3 | never |
| 60 | `index_group_26_share` | T, P | same for 26 | never |
| 61 | `index_group_4_share` | T, P | same for 4 | never |
| 62 | `product_group_8_share` | T, P | lines in `Garment Upper body` / lines | never |
| 63 | `product_group_7_share` | T, P | same for `Garment Lower body` | never |
| 64 | `product_group_6_share` | T, P | same for `Garment Full body` | never |
| 65 | `product_group_17_share` | T, P | same for `Underwear` | never |
| 66 | `product_group_16_share` | T, P | same for `Swimwear` | never |
| 67 | `product_group_1_share` | T, P | same for `Accessories` | never |
| 68 | `last_purchase_gap` | T | newest gap | 1 shopping day |
| 69 | `gap_acceleration` | T | #68 − #10 | 1 shopping day |
| 70 | `spending_momentum_30_90` | T | #15 / #16 | no spending in 90 days |
| 71 | `purchase_momentum_30_90` | T | #12 / #14 | no purchase in 90 days |
| 72 | `active_days_momentum_30_90` | T | #23 / #24 | no purchase in 90 days |
| 73 | `avg_spend_per_active_day` | T | #3 / #6 | never |
| 74 | `repeat_article_rate` | T | 1 − #5 / #2 | never |
| 75 | `repeat_department_rate` | T, P | 1 − #38 / #2 | never |
| 76 | `customer_fn_flag` | C | 1 or 0; empty = 0 | no customer row |
| 77 | `customer_active_flag` | C | 1 or 0; empty = 0 | no customer row |
| 78 | `club_member_status_code` | C | ACTIVE 2, PRE-CREATE 1, LEFT CLUB 0 | other values, empty, no row |
| 79 | `fashion_news_frequency_code` | C | Regularly 2, Monthly 1, NONE 0 | other values, empty, no row |
| 80 | `is_dominant_postal_code` | none | always missing, as in training ([why](LIMITATIONS.md)) | always |

## Fixed lookup data

`model/manifest.json` holds the feature order, the thresholds, the numbers of the index and product groups in #57 to #67, and the table "product group name → number". The notebook built that table
from the article file and did **not** save it with the model. It was rebuilt from the same file, and its numbers match the notebook's feature names.

## Agreement with the notebook

The original notebook code and this service were run on the same real history. For all 740,816 customers at 2020-09-22, all 59,265,280 values are **identical** (difference 0; allowed 0.00001 relative).
