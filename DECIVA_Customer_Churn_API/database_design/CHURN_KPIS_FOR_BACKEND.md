# Customer Churn KPIs for the backend

> **ASP.NET Core owns the public KPI endpoints and calculates the KPIs from stored results in SQL Server. Python only scores.
> Reading a KPI must never start the model again.**

This guide helps you choose KPIs. It does not design screens. All endpoints here are **proposed**: none of them is implemented.
Queries: [kpi_queries.sql](kpi_queries.sql). Tables: [CHURN_DATABASE_DESIGN.md](CHURN_DATABASE_DESIGN.md).

## Choose

| Priority | KPI | Available | Query |
|---|---|---|---|
| **1. Start with these** | Eligible and scored customers, coverage | After scoring | K1 |
| | Priority customers, number and share | After scoring, once the team has set a limit | K1 |
| | Risk distribution | After scoring | K2 |
| **2. Add next** | Mean risk | After scoring | K1 |
| | Risk movement, newly priority customers | From the second comparable run | K3 |
| | Breakdown by segment | After scoring, needs the segment field | K4 |
| | Actual churn rate, precision, recall, false-positive rate, calibration gap | 90 days after the scoring date | K6 |
| **3. Only when justified** | Expected number of churners | After the calibration check | K1 |
| | Past spend at risk | Needs prices in real money | K5 |

**Not a KPI:** the share of customers with the model's own `High` tier or `predicted_churn = 1`. In the reported test it was 92% of all customers.

## Rules for every KPI

1. **Take the organization from the signed-in user**, never from the request.
2. **Pick one run with K0**, then use its `ChurnRunId` everywhere. Never aggregate over all rows of `ChurnPredictions`: reruns would count twice.
3. **Compare only equal versions.** K0b finds an earlier run with the same model and threshold version. If there is none, show no movement.
4. **One row per customer.** Never join predictions directly to sales lines. Sum the sales per customer first (K5). In the example below, customer 0001 has 3 sales lines and would count three times.
5. **0 and "unknown" differ.** A count without rows is 0. A ratio with denominator 0 is `null`, never 0%.
6. **Send `asOfDate`, `modelVersion` and `priorityCutoff`** with every answer, so that the reader knows what the number means.
7. **Filters** (segment, store, date) go into the query for customers. Keep `ChurnRunId` and `OrganizationId` in every query.

**Priority limit.** `@PriorityCutoff` is a business decision, stored in the backend's settings. 0.50 is used here as an example. It is not the model's decision threshold (0.16496).

Query K0:

```sql
SELECT TOP (1) r.ChurnRunId, r.AsOfDate, r.OutcomeEndDate, r.AIModelVersionId, r.ThresholdVersion
FROM dbo.ChurnRuns AS r
WHERE r.OrganizationId = @OrganizationId AND r.IsActive = 1 AND r.HorizonDays = 90
ORDER BY r.AsOfDate DESC;
```

Query K0b:

```sql
SELECT TOP (1) p.ChurnRunId
FROM dbo.ChurnRuns AS r
JOIN dbo.ChurnRuns AS p ON p.OrganizationId = r.OrganizationId AND p.HorizonDays = r.HorizonDays AND p.AIModelVersionId = r.AIModelVersionId
                       AND p.ThresholdVersion = r.ThresholdVersion AND p.IsActive = 1 AND p.AsOfDate < r.AsOfDate
WHERE r.OrganizationId = @OrganizationId AND r.ChurnRunId = @ChurnRunId
ORDER BY p.AsOfDate DESC;
```

## Example data

Fictional Shop A knows 10 customers. The current run is number 3, of 2020-09-28. Run 1 is of 2020-06-30. Run 2 is an older attempt for 2020-09-28 that run 3 replaced, run 4 failed, and run 5 belongs to another
company. The complete data is in [kpi_example_data.sql](kpi_example_data.sql).

| Customer | Club status | Run 1 (June) | Really happened by 2020-09-28 | Run 3 (September) | Spend in 180 days |
|---|---|---|---|---|---|
| 0001 | ACTIVE | 0.60 | Churned | 0.90 | 150 |
| 0002 | PRE-CREATE | 0.70 | Churned | 0.80 | 200 |
| 0003 | ACTIVE | 0.40 | Retained | 0.60 | 40 |
| 0004 | PRE-CREATE | 0.55 | Retained | 0.50 | 60 |
| 0005 | ACTIVE | 0.45 | Churned | 0.40 | 100 |
| 0006 | PRE-CREATE | 0.20 | Retained | 0.30 | 50 |
| 0007 | ACTIVE | 0.30 | Retained | 0.10 | 300 |
| 0008 | ACTIVE | not known | | 0.05 | 20 |
| 0009 | ACTIVE | 0.85 | Unknown (deleted) | not scored | |
| 0010 | ACTIVE | not scored | | not scored | |

---

# A. Available after scoring

Scope: the current active run of one organization.

## Eligible customers, scored customers, coverage

| | |
|---|---|
| Meaning | How many customers does the churn view talk about, and is the result complete? |
| Eligible | Customers with a purchase in the 180 days ending at `AsOfDate`. **Saved from `counts.customers_eligible` when the run finishes**, in `ChurnRuns.CustomersEligible`. Do not calculate it later: sales and customers change |
| Scored | `COUNT(ChurnPredictions.CustomerId)` of the run |
| Scoring coverage | scored / eligible. Numerator: scored. Denominator: `CustomersEligible`. Always 100% for an activated run, so anything else is an error |
| Eligible share | eligible / known. Denominator: `ChurnRuns.CustomersKnown`. Tells how many customers are recent buyers |
| Zero or null | No active run: answer 404 "no result yet". Denominator 0: `null` |
| Example | 8 eligible, 8 scored, 8 / 8 = 100%. Eligible share 8 / 10 = **80%** |

## Priority customers

| | |
|---|---|
| Meaning | How many customers should the company look at first? |
| Number | Customers with `ChurnProbability >= @PriorityCutoff` |
| Share | priority / scored. Not "churn rate": it is a prediction |
| Filters | Segment fields of `Customers` |
| Zero or null | Nobody above the limit: 0 and 0%. No scored customers: share `null` |
| Example | 0.90, 0.80, 0.60 and 0.50 are at least 0.50: **4** of 8 = **50%** |
| Alternative | "The 10% with the highest scores". The number is then fixed by the budget, and the limit moves with every run |

## Mean risk and expected churners

| | |
|---|---|
| Meaning | Average predicted probability, and the number of churners the model expects |
| Mean risk | `SUM(ChurnProbability)` / scored |
| Expected churners | `SUM(ChurnProbability)` |
| Use it when | The scores are real probabilities. They are only roughly: at 2020-06-24 the model expected **51.4%** churners and **48.4%** churned; for store-only customers it was 8 points too high. Show mean risk only as a trend. **Do not show expected churners** until the calibration gap of a finished run is small, also for the important customer groups (suggestion: within 1 percentage point) |
| Zero or null | No scored customers: `null` |
| Example | Sum 3.65. Mean 3.65 / 8 = **0.456**. Expected churners **3.65** |

Query K1:

```sql
SELECT r.CustomersKnown, r.CustomersEligible, COUNT(p.CustomerId) AS CustomersScored,
       COUNT(p.CustomerId) * 1.0 / NULLIF(r.CustomersEligible, 0) AS ScoringCoverage,
       r.CustomersEligible * 1.0 / NULLIF(r.CustomersKnown, 0) AS EligibleShare,
       SUM(CASE WHEN p.ChurnProbability >= @PriorityCutoff THEN 1 ELSE 0 END) AS PriorityCustomers,
       SUM(CASE WHEN p.ChurnProbability >= @PriorityCutoff THEN 1.0 ELSE 0 END) / NULLIF(COUNT(p.CustomerId), 0) AS PriorityShare,
       AVG(p.ChurnProbability) AS MeanRisk, SUM(p.ChurnProbability) AS ExpectedChurners
FROM dbo.ChurnRuns AS r
LEFT JOIN dbo.ChurnPredictions AS p ON p.ChurnRunId = r.ChurnRunId AND p.OrganizationId = r.OrganizationId
WHERE r.OrganizationId = @OrganizationId AND r.ChurnRunId = @ChurnRunId
GROUP BY r.CustomersKnown, r.CustomersEligible;
```

## Risk distribution

| | |
|---|---|
| Meaning | Are there a few customers in danger, or many? |
| Formula | Customers per band / scored customers |
| Bands | 1: below 0.2, 2: 0.2 to below 0.4, 3: 0.4 to below 0.6, 4: 0.6 to below 0.8, 5: from 0.8 |
| Zero or null | A band without customers has no row in SQL. Fill it with 0 in C# |
| Example | 2, 1, 2, 1, 2 customers = **25%, 12.5%, 25%, 12.5%, 25%** |

Query K2:

```sql
SELECT b.Band, COUNT(*) AS Customers, COUNT(*) * 1.0 / SUM(COUNT(*)) OVER () AS Share
FROM (SELECT CASE WHEN p.ChurnProbability >= 0.8 THEN 5 WHEN p.ChurnProbability >= 0.6 THEN 4 WHEN p.ChurnProbability >= 0.4 THEN 3
                  WHEN p.ChurnProbability >= 0.2 THEN 2 ELSE 1 END AS Band
      FROM dbo.ChurnPredictions AS p WHERE p.OrganizationId = @OrganizationId AND p.ChurnRunId = @ChurnRunId) AS b
GROUP BY b.Band
ORDER BY b.Band;
```

---

# B. Needs history or more fields

## Risk movement and newly priority customers

| | |
|---|---|
| Meaning | Is the same group of customers becoming riskier? |
| Needs | Two active runs with the same model and threshold version (K0b) |
| Scope | **Matched customers only**: scored in both runs. New and lost customers would change the average without anyone's risk changing. Show the number of matched customers |
| Change | mean risk now − mean risk before, both over matched customers |
| Newly priority | Matched customers from below the limit to at or above it. A customer without an earlier score is "new", not "newly priority" |
| Zero or null | No earlier comparable run, or no matched customers: `null` |
| Example | Customers 0001 to 0007. Now 3.60 / 7 = 0.514. Before 3.20 / 7 = 0.457. Change **+0.057**. Only 0003 moved from 0.40 to 0.60: newly priority **1** |

Query K3:

```sql
SELECT COUNT(*) AS MatchedCustomers, AVG(n.ChurnProbability) AS MeanRiskNow, AVG(o.ChurnProbability) AS MeanRiskBefore,
       AVG(n.ChurnProbability) - AVG(o.ChurnProbability) AS MeanRiskChange,
       SUM(CASE WHEN n.ChurnProbability >= @PriorityCutoff AND o.ChurnProbability < @PriorityCutoff THEN 1 ELSE 0 END) AS NewlyPriority,
       SUM(CASE WHEN n.ChurnProbability < @PriorityCutoff AND o.ChurnProbability >= @PriorityCutoff THEN 1 ELSE 0 END) AS NoLongerPriority
FROM dbo.ChurnPredictions AS n
JOIN dbo.ChurnPredictions AS o ON o.CustomerId = n.CustomerId AND o.OrganizationId = n.OrganizationId AND o.ChurnRunId = @PreviousRunId
WHERE n.OrganizationId = @OrganizationId AND n.ChurnRunId = @ChurnRunId;
```

## Breakdown by segment

| | |
|---|---|
| Meaning | Where are the priority customers? |
| Needs | A field on `Customers`. Club status is used here. Region, store or signup period need new columns |
| Formula | K1 per group. Denominator: scored customers **of the group** |
| Caution | The field has today's value, not the value at `AsOfDate`. Save it with the run if history matters. Hide groups below about 100 customers. Do not rank people by age or other personal traits |
| Zero or null | Empty field: group "Unknown" |
| Example | ACTIVE: 2 of 5 = **40%**, mean 0.41. PRE-CREATE: 2 of 3 = **67%**, mean 0.533 |

Query K4:

```sql
SELECT COALESCE(c.ClubMemberStatus, 'Unknown') AS Segment, COUNT(*) AS Customers,
       SUM(CASE WHEN p.ChurnProbability >= @PriorityCutoff THEN 1 ELSE 0 END) AS PriorityCustomers, AVG(p.ChurnProbability) AS MeanRisk
FROM dbo.ChurnPredictions AS p
JOIN dbo.Customers AS c ON c.CustomerId = p.CustomerId AND c.OrganizationId = p.OrganizationId
WHERE p.OrganizationId = @OrganizationId AND p.ChurnRunId = @ChurnRunId
GROUP BY COALESCE(c.ClubMemberStatus, 'Unknown')
ORDER BY Segment;
```

## Past spend at risk

| | |
|---|---|
| Meaning | How much of the recent revenue came from customers who may leave? |
| Formula | `SUM(spend in the 180 days × ChurnProbability)`. Share: divided by the total spend of scored customers |
| Needs | `UnitPrice` in real money. **Not possible with the H&M data**, whose prices are scaled numbers without a currency |
| Assumptions | It describes the past, and is not a forecast of lost revenue. It ignores margin and returns, and needs calibrated probabilities |
| Zero or null | No spend: share `null` |
| Example | 150×0.90 + 200×0.80 + 40×0.60 + 60×0.50 + 100×0.40 + 50×0.30 + 300×0.10 + 20×0.05 = **435** of 920 = **47.3%** |

Query K5:

```sql
WITH Spend AS (
    SELECT t.CustomerId, SUM(i.Quantity * i.UnitPrice) AS Spend180
    FROM dbo.ChurnRuns AS r
    JOIN dbo.SalesTransactions AS t ON t.OrganizationId = r.OrganizationId AND t.SaleDate > DATEADD(DAY, -180, r.AsOfDate) AND t.SaleDate <= r.AsOfDate
    JOIN dbo.SalesTransactionItems AS i ON i.SalesTransactionId = t.SalesTransactionId AND i.OrganizationId = t.OrganizationId
    WHERE r.OrganizationId = @OrganizationId AND r.ChurnRunId = @ChurnRunId AND t.Status = 'Completed' AND i.IsReturn = 0
    GROUP BY t.CustomerId
)
SELECT COUNT(*) AS Customers, SUM(s.Spend180) AS TotalSpend, SUM(s.Spend180 * p.ChurnProbability) AS SpendAtRisk,
       SUM(s.Spend180 * p.ChurnProbability) / NULLIF(SUM(s.Spend180), 0) AS SpendAtRiskShare
FROM dbo.ChurnPredictions AS p
JOIN Spend AS s ON s.CustomerId = p.CustomerId
WHERE p.OrganizationId = @OrganizationId AND p.ChurnRunId = @ChurnRunId;
```

---

# C. Needs complete future outcomes

An outcome is known when **all sales up to `AsOfDate` + 90 days are imported**. Until then these KPIs are `null`, with the text "available from" `OutcomeEndDate` + 1 day.

- Scope: the customers of the **original** run, with their **original** scores.
- `Unknown` and missing outcomes are left out of every formula below. They are never "retained".
- The predicted priority share is **not** the actual churn rate.

| KPI | Meaning | Numerator | Denominator | Example at 0.50 |
|---|---|---|---|---|
| Outcome coverage | How complete is the check? | Churned + retained | Scored customers | 7 / 8 = **87.5%** |
| Actual churn rate | How many really stopped buying? | Churned | Churned + retained | 3 / 7 = **42.9%** |
| Precision | How many of the flagged customers churned? | Flagged and churned | Flagged with a known outcome | 2 / 3 = **66.7%** |
| Recall | How many churners were flagged? | Flagged and churned | Churned | 2 / 3 = **66.7%** |
| False-positive rate | How many loyal customers were flagged? | Flagged and retained | Retained | 1 / 4 = **25%** |
| Calibration gap | Are the probabilities too high or too low? | Mean probability − actual churn rate, over known outcomes | | 0.457 − 0.429 = **+0.029** |

A denominator of 0 gives `null`. With the model's own threshold (0.16496) the same run has recall 100%, precision 43% and a false-positive rate of 100%: it flags everybody. This is why the limit matters.

**Contacted customers.** If priority customers received an offer, their outcome includes the effect of the offer. Precision then looks worse when the offer works. Keep a small group without contact to measure this.

Query K6:

```sql
SELECT COUNT(*) AS ScoredCustomers, COUNT(x.Known) AS KnownOutcomes, COUNT(x.Known) * 1.0 / NULLIF(COUNT(*), 0) AS OutcomeCoverage,
       SUM(x.Churned) * 1.0 / NULLIF(COUNT(x.Known), 0) AS ActualChurnRate,
       SUM(x.Flagged * x.Churned) * 1.0 / NULLIF(SUM(x.Flagged * x.Known), 0) AS Precision_,
       SUM(x.Flagged * x.Churned) * 1.0 / NULLIF(SUM(x.Churned), 0) AS Recall_,
       SUM(x.Flagged * (1 - x.Churned)) * 1.0 / NULLIF(SUM(1 - x.Churned), 0) AS FalsePositiveRate,
       AVG(CASE WHEN x.Known = 1 THEN x.ChurnProbability END) - SUM(x.Churned) * 1.0 / NULLIF(COUNT(x.Known), 0) AS CalibrationGap
FROM (SELECT p.ChurnProbability, CASE WHEN p.ChurnProbability >= @Cutoff THEN 1 ELSE 0 END AS Flagged,
             CASE WHEN o.Outcome IN ('Churned', 'Retained') THEN 1 END AS Known,                             -- NULL for Unknown and for "not yet"
             CASE o.Outcome WHEN 'Churned' THEN 1 WHEN 'Retained' THEN 0 END AS Churned
      FROM dbo.ChurnRuns AS r
      JOIN dbo.ChurnPredictions AS p ON p.ChurnRunId = r.ChurnRunId AND p.OrganizationId = r.OrganizationId
      LEFT JOIN dbo.ChurnOutcomes AS o ON o.OrganizationId = r.OrganizationId AND o.CustomerId = p.CustomerId AND o.AsOfDate = r.AsOfDate AND o.HorizonDays = r.HorizonDays
      WHERE r.OrganizationId = @OrganizationId AND r.ChurnRunId = @ChurnRunId) AS x;
```

---

# Proposed endpoints

| Endpoint | Answer | Queries |
|---|---|---|
| `GET /api/churn/summary` | Coverage, priority customers, mean risk | K0, K1 |
| `GET /api/churn/risk-distribution` | Five bands | K0, K2 |
| `GET /api/churn/movement` | Matched comparison | K0, K0b, K3 |
| `GET /api/churn/segments?by=clubStatus` | One row per segment. Accept only a fixed list of names for `by` | K0, K4 |
| `GET /api/churn/spend-at-risk` | Only with real money | K0, K5 |
| `GET /api/churn/runs/{id}/performance` | Results against reality | K6 |

None of them takes an organization ID. A run of another organization answers 404.

Example answer of `GET /api/churn/summary`, with the fictional data:

```json
{
  "asOfDate": "2020-09-28",
  "outcomeKnownFrom": "2020-12-28",
  "modelVersion": "churn_v3_xgb_full",
  "thresholdVersion": "f2-2020-03-26",
  "priorityCutoff": 0.50,
  "customers": { "known": 10, "eligible": 8, "scored": 8, "notScored": 2 },
  "scoringCoverage": 1.0,
  "eligibleShare": 0.8,
  "priority": { "customers": 4, "share": 0.5 },
  "meanRisk": 0.45625,
  "expectedChurners": null,
  "notes": ["expectedChurners is hidden until the calibration check has passed"]
}
```
