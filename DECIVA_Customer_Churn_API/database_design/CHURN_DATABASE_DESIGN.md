# Customer Churn: database design

For the backend team, while the DECIVA ERD is being designed. This is a **proposal**: table and column names are examples, and nothing here has been run on a
SQL Server. The churn service never connects to the database.

Files in this folder:

| File | Content |
|---|---|
| [churn_erd.mmd](churn_erd.mmd) | The diagram below as Mermaid source |
| [reference_schema.sql](reference_schema.sql) | All tables, keys and indexes |
| [example_queries.sql](example_queries.sql) | Exports, saving and activating a result, lookups, outcomes |
| [CHURN_KPIS_FOR_BACKEND.md](CHURN_KPIS_FOR_BACKEND.md) ([PDF](CHURN_KPIS_FOR_BACKEND.pdf)) | **Which KPIs you can offer**, with formulas, SQL and examples |
| [kpi_queries.sql](kpi_queries.sql), [kpi_example_data.sql](kpi_example_data.sql) | The KPI queries and a small fictional dataset |

## In short

- **Reuse** Organizations, Customers, Products, SalesTransactions, SalesTransactionItems, AIModels and AIModelVersions. The names are those of the Product Demand design.
- **Add four tables:** `ChurnRuns`, `ChurnPredictions`, `ChurnExclusions`, `ChurnOutcomes`.
- **Add some columns** to the shared tables, listed below.

## Diagram

```mermaid
erDiagram
    direction LR
    Organizations ||--o{ Customers : owns
    Organizations ||--o{ Products : owns
    Customers ||--o{ ChurnPredictions : "is scored in"
    Customers ||--o{ ChurnExclusions : "is not scored in"
    Customers ||--o{ ChurnOutcomes : "really did"
    Customers |o--o{ SalesTransactions : makes
    SalesTransactions ||--|{ SalesTransactionItems : contains
    Products ||--o{ SalesTransactionItems : "sold in"
    AIModels ||--o{ AIModelVersions : has
    AIModelVersions |o--o{ ChurnRuns : "scored by"
    Organizations ||--o{ ChurnRuns : requests
    ChurnRuns ||--o{ ChurnPredictions : produces
    ChurnRuns ||--o{ ChurnExclusions : "leaves out"

    Organizations {
        int OrganizationId PK
        date SalesHistoryStart
        date SalesCompleteThrough
    }
    Customers {
        int CustomerId PK
        int OrganizationId FK
        nvarchar ExternalCustomerId "unique per organization"
        varchar ClubMemberStatus
        bit IsDeleted
    }
    Products {
        int ProductId PK
        int OrganizationId FK
        int ArticleId "unique per organization"
        int DepartmentNo
    }
    SalesTransactions {
        bigint SalesTransactionId PK
        int OrganizationId FK
        int CustomerId FK "empty if anonymous"
        date SaleDate
        varchar Status
    }
    SalesTransactionItems {
        bigint SalesTransactionItemId PK
        bigint SalesTransactionId FK
        int OrganizationId FK
        int ProductId FK
        int Quantity
        decimal UnitPrice
        bit IsReturn
    }
    AIModels {
        int AIModelId PK
        varchar ModelKey UK
    }
    AIModelVersions {
        int AIModelVersionId PK
        int AIModelId FK
        varchar Version
    }
    ChurnRuns {
        bigint ChurnRunId PK
        int OrganizationId FK
        int AIModelVersionId FK
        uniqueidentifier ServiceRunId UK
        varchar IdempotencyKey "unique per organization"
        date AsOfDate
        smallint HorizonDays
        varchar Status
        bit IsActive "one per date and horizon"
    }
    ChurnPredictions {
        bigint ChurnRunId PK, FK
        int CustomerId PK, FK
        int OrganizationId FK
        decimal ChurnProbability
        varchar RiskTier
    }
    ChurnExclusions {
        bigint ChurnRunId PK, FK
        int CustomerId PK, FK
        int OrganizationId FK
        varchar Reason
    }
    ChurnOutcomes {
        int OrganizationId PK, FK
        date AsOfDate PK
        smallint HorizonDays PK
        int CustomerId PK, FK
        varchar Outcome
    }
```

`ChurnOutcomes` belongs to a customer and a date, not to a run, so a rerun of the same date uses the same outcomes.

## What the shared tables need

| Table | Column | For | Status |
|---|---|---|---|
| Organizations | `SalesHistoryStart`, `SalesCompleteThrough` | Choosing the date, and knowing when outcomes are final | Required |
| Customers | `ExternalCustomerId` as text, case-sensitive | The `customer_id` sent to the service | Required |
| Customers | `Age`, `ReceivesFashionNews`, `IsActiveForNews`, `ClubMemberStatus`, `FashionNewsFrequency` | Model inputs. May be NULL, but the columns must be in the export | Required |
| Customers | `IsDeleted` | Leaving out deleted customers | Required |
| Products | `ProductTypeNo`, `GraphicalAppearanceNo`, `ColourGroupCode`, `DepartmentNo`, `IndexGroupNo`, `GarmentGroupNo`, `ProductGroupName` | Model inputs. H&M's numbers | Required |
| SalesTransactions | `CustomerId` (NULL for anonymous sales), `SalesChannelId` (1 store, 2 online) | Model inputs | Required |

The Product Demand design has no customer on a sale. Without `SalesTransactions.CustomerId`, churn scoring is impossible, so decide this first.

## The new tables

### ChurnRuns: one row per attempt

| Column | Meaning | Filled from |
|---|---|---|
| `IdempotencyKey` | Repeating a submission does not create a second run | Backend, before the upload |
| `ServiceRunId` | The service's `run_id` | Submission |
| `AIModelVersionId`, `ThresholdVersion`, `DecisionThreshold` | Which model and limit produced the result | `model` in the status |
| `AsOfDate`, `HorizonDays`, `HistoryStart` | What was scored | Backend |
| `OutcomeEndDate` | Last day of the 90 days. Calculated | |
| `Status`, `IsActive` | Pending, Running, Succeeded, Failed. Only one active run per organization, date and horizon | Backend |
| `CustomersKnown`, `CustomersEligible`, `CustomersScored` | **The only source for coverage KPIs.** They cannot be recalculated later, because customers and sales change | `counts` in the status |
| `WarningsJson`, `ErrorCode`, `ErrorMessage` | For the administrator | Status |

### ChurnPredictions: one row per run and customer

`ChurnProbability` DECIMAL(9,8), `PredictedChurn` and `RiskTier` as received. Never updated. A new run adds new rows, so history stays intact. Business bands such as "priority" are
**not** stored here: they are calculated from the probability, so the team can change the limit without scoring again.

### ChurnExclusions: known customers without a score

One row per run and customer, with the reason. Shown as "not scored", never as low risk.

### ChurnOutcomes: what really happened

`Churned`, `Retained` or `Unknown`, written by query 8 after the 90 days are completely imported. **No row means "not known yet"**, never "retained".

## Rules

| Rule | How it is enforced |
|---|---|
| No data of another organization | `OrganizationId` in every row, and in the foreign keys to runs and customers. Every query filters by it |
| External to internal ID | `(OrganizationId, ExternalCustomerId)` is unique, with a binary collation: `00123`, `123` and `ab`, `AB` stay different |
| One prediction per run and customer | Primary key |
| One active run per date | Unique filtered index `UX_ChurnRuns_Active` |
| Reruns | New `ChurnRuns` row. Activation switches the old one off in the same transaction |
| All or nothing | Query 5 compares the number of stored rows with `row_count` and rolls back on any difference |
| Failed runs change nothing | Only a succeeded, complete run can have `IsActive = 1` (check constraint) |

"The current result" is the active run with the newest `AsOfDate`. Older active runs are the history for trends.

**Size.** One H&M-sized run is about 741,000 prediction rows and 631,000 exclusion rows. Twelve runs a year make about 16 million rows. If that is too much, keep exclusions for the newest run only; the counts stay in `ChurnRuns`.

## Data flow

```mermaid
sequenceDiagram
    participant J as .NET job
    participant S as SQL Server
    participant P as Churn service
    J->>S: Insert ChurnRuns (Pending, key)
    J->>S: Read sales, customers, products
    J->>P: POST /v1/churn/runs
    P-->>J: 202, run_id
    J->>S: Save run_id (Running)
    loop until finished
        J->>P: GET status
    end
    J->>P: GET predictions.csv, exclusions.csv
    J->>J: Verify every row
    J->>S: One transaction: insert rows, switch active run
    Note over J,S: 90 days later
    J->>S: Insert ChurnOutcomes
```

## Needed, calculated, optional

| Kind | What |
|---|---|
| **Required input** | The columns listed above and 180 days of sales |
| **Calculated by Python, not stored** | The 80 model inputs |
| **Optional, for speed** | A table with one row per customer and month (spend, lines) for value KPIs. Add it only if query K5 is too slow |
| **Optional** | A `ChurnContacts` table (who was contacted, when, with what). Needed to learn whether offers work |

## Open decisions

| # | Question | Suggested start | Who |
|---|---|---|---|
| 1 | Which companies get churn scores? | H&M only. The model does not fit others | Project team |
| 2 | Which customers are "priority"? | A fixed limit, for example 0.50, or the top 10%. Not the model's own `High` | Business owner |
| 3 | Do fully returned purchases count as activity? | Yes, as in training | Project team |
| 4 | How often is scoring run? | Monthly | Project team |
| 5 | How long are runs kept? | At least 15 months, for year-on-year comparison | Project team |
| 6 | What happens when a customer asks for deletion? | Set `IsDeleted`, remove personal fields, keep the numeric rows. Check with your legal adviser | Project team |
| 7 | Is `ArticleId` a number everywhere? | Yes for H&M. The service compares it as text, so both exports must print it the same way | Backend developer |
