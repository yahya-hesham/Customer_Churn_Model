# Limitations

## Before any business use

1. **The model file is a regenerated one.** It reproduces every saved result of the original run. See [model/README.md](../model/README.md).
2. **It is valid for H&M data only.** Prices are in H&M's scaled unit, department and group numbers are H&M's own, and the club statuses are H&M's. Another company needs its own model.
   The price check stops the most likely mistake. It cannot detect different department numbers.
3. **Customer profile fields probably leak later information.** Club status, news settings and age come from one undated customer table saved at the end of the data, and were used
   for dates up to 14 months earlier. A customer who came back later may have a different status *because* they came back. Customers with status `PRE-CREATE` churned 16 to 22 percentage points
   more often than `ACTIVE` customers with the same recency and number of shopping days. That fits leakage, but does not prove it. Reported accuracy may be too high.
   **It also shapes the list of customers to contact:** `PRE-CREATE` customers are 3% of all customers, but 26% of the 10% with the highest scores.
4. **The test date is not untouched.** Four model generations were compared on the same 2020-06-24 customers. The result is chronological, but somewhat optimistic.
5. **The decision threshold flags 92% of customers.** See the model card.
6. **The scores are too high on average:** 51.4% expected, 48.4% really churned. For customers who only buy in stores they are 8 points too high.

## What to expect in use

- **Old data.** Training ends in 2020, and the period includes the first Covid-19 lockdowns. Later dates get the warning `AS_OF_AFTER_VALIDATED_PERIOD`.
- **Few purchases, little knowledge.** One purchase is enough for a score. Gap-based inputs are then missing.
- **Age is an input.** A list of the 10% with the highest scores contains 6% of the customers aged 26 to 35 and 13% of those over 50. Their real churn differs much less (46% and 51%). About 83% of the selected customers churned in every age group. This is no proof of fairness. Do not use the score to refuse a service or set a price for a person.
- **It says who, not why or what helps.** The score is not evidence that an offer would change anything. That needs a test with a control group.
- **`is_dominant_postal_code` never worked.** The text True/False was read as a number, so the model always saw "missing". The service keeps it missing, because sending real values would change the model's behaviour.
- **Returned goods count as purchases**, as in training.
