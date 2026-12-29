/* Fictional data for the worked examples in CHURN_KPIS_FOR_BACKEND.md. Small enough to check by hand. Not real customers.
   Works in an EMPTY scratch database created from reference_schema.sql. Never load it into a shared database. */

SET IDENTITY_INSERT dbo.Organizations ON;
INSERT INTO dbo.Organizations (OrganizationId, Name, SalesHistoryStart, SalesCompleteThrough) VALUES
 (1, N'Fictional Shop A', '2020-01-01', '2020-09-28'), (2, N'Fictional Shop B', '2020-01-01', '2020-09-28');
SET IDENTITY_INSERT dbo.Organizations OFF;

SET IDENTITY_INSERT dbo.Customers ON;
INSERT INTO dbo.Customers (CustomerId, OrganizationId, ExternalCustomerId, ClubMemberStatus, IsDeleted) VALUES
 (1, 1, N'0001', 'ACTIVE', 0), (2, 1, N'0002', 'PRE-CREATE', 0), (3, 1, N'0003', 'ACTIVE', 0), (4, 1, N'0004', 'PRE-CREATE', 0), (5, 1, N'0005', 'ACTIVE', 0),
 (6, 1, N'0006', 'PRE-CREATE', 0), (7, 1, N'0007', 'ACTIVE', 0), (8, 1, N'0008', 'ACTIVE', 0), (9, 1, N'0009', 'ACTIVE', 1), (10, 1, N'0010', 'ACTIVE', 0),
 (101, 2, N'0001', 'ACTIVE', 0);
SET IDENTITY_INSERT dbo.Customers OFF;

SET IDENTITY_INSERT dbo.Products ON;
INSERT INTO dbo.Products (ProductId, OrganizationId, ArticleId, ProductGroupName) VALUES (1, 1, 111, N'Shoes'), (2, 1, 222, N'Shoes'), (3, 2, 111, N'Shoes');
SET IDENTITY_INSERT dbo.Products OFF;

SET IDENTITY_INSERT dbo.AIModels ON;
INSERT INTO dbo.AIModels (AIModelId, ModelKey, DisplayName) VALUES (1, 'customer_churn', N'Customer churn');
SET IDENTITY_INSERT dbo.AIModels OFF;

SET IDENTITY_INSERT dbo.AIModelVersions ON;
INSERT INTO dbo.AIModelVersions (AIModelVersionId, AIModelId, Version, Algorithm) VALUES (1, 1, 'churn_v3_xgb_full', N'XGBoost + Platt scaling');
SET IDENTITY_INSERT dbo.AIModelVersions OFF;

SET IDENTITY_INSERT dbo.ChurnRuns ON;
INSERT INTO dbo.ChurnRuns (ChurnRunId, OrganizationId, IdempotencyKey, AIModelVersionId, ThresholdVersion, AsOfDate, HorizonDays, HistoryStart, Status, IsActive, CustomersKnown, CustomersEligible, CustomersScored) VALUES
 (1, 1, 'june',        1, 'f2-2020-03-26', '2020-06-30', 90, '2020-01-03', 'Succeeded', 1, 9, 8, 8),
 (2, 1, 'sept-first',  1, 'f2-2020-03-26', '2020-09-28', 90, '2020-04-02', 'Succeeded', 0, 10, 8, 8),   -- replaced by run 3
 (3, 1, 'sept-rerun',  1, 'f2-2020-03-26', '2020-09-28', 90, '2020-04-02', 'Succeeded', 1, 10, 8, 8),
 (4, 1, 'later-fail',  1, 'f2-2020-03-26', '2020-09-29', 90, '2020-04-03', 'Failed',    0, NULL, NULL, NULL),
 (5, 2, 'shop-b',      1, 'f2-2020-03-26', '2020-09-28', 90, '2020-04-02', 'Succeeded', 1, 1, 1, 1);
SET IDENTITY_INSERT dbo.ChurnRuns OFF;

INSERT INTO dbo.ChurnPredictions (ChurnRunId, CustomerId, OrganizationId, ChurnProbability, PredictedChurn, RiskTier) VALUES
 (1, 1, 1, 0.60, 1, 'High'), (1, 2, 1, 0.70, 1, 'High'), (1, 3, 1, 0.40, 1, 'High'), (1, 4, 1, 0.55, 1, 'High'),
 (1, 5, 1, 0.45, 1, 'High'), (1, 6, 1, 0.20, 1, 'High'), (1, 7, 1, 0.30, 1, 'High'), (1, 9, 1, 0.85, 1, 'High'),
 (2, 1, 1, 0.99, 1, 'High'), (2, 2, 1, 0.99, 1, 'High'), (2, 3, 1, 0.99, 1, 'High'), (2, 4, 1, 0.99, 1, 'High'),
 (2, 5, 1, 0.99, 1, 'High'), (2, 6, 1, 0.99, 1, 'High'), (2, 7, 1, 0.99, 1, 'High'), (2, 8, 1, 0.99, 1, 'High'),
 (3, 1, 1, 0.90, 1, 'High'), (3, 2, 1, 0.80, 1, 'High'), (3, 3, 1, 0.60, 1, 'High'), (3, 4, 1, 0.50, 1, 'High'),
 (3, 5, 1, 0.40, 1, 'High'), (3, 6, 1, 0.30, 1, 'High'), (3, 7, 1, 0.10, 0, 'Medium'), (3, 8, 1, 0.05, 0, 'Low'),
 (5, 101, 2, 0.95, 1, 'High');

SET IDENTITY_INSERT dbo.SalesTransactions ON;
INSERT INTO dbo.SalesTransactions (SalesTransactionId, OrganizationId, CustomerId, TransactionNumber, SaleDate, SalesChannelId, Status) VALUES
 (1, 1, 1, N'S1', '2020-05-10', 1, 'Completed'), (2, 1, 1, N'S2', '2020-06-12', 2, 'Completed'), (3, 1, 2, N'S3', '2020-06-20', 2, 'Completed'), (4, 1, 3, N'S4', '2020-08-15', 1, 'Completed'),
 (5, 1, 4, N'S5', '2020-07-20', 1, 'Completed'), (6, 1, 5, N'S6', '2020-05-30', 2, 'Completed'), (7, 1, 6, N'S7', '2020-08-01', 2, 'Completed'), (8, 1, 7, N'S8', '2020-09-10', 1, 'Completed'),
 (9, 1, 8, N'S9', '2020-09-20', 1, 'Completed'), (10, 1, 9, N'S10', '2020-01-20', 1, 'Completed'), (11, 1, 2, N'S11', '2020-08-08', 2, 'Cancelled'), (12, 2, 101, N'S1', '2020-09-01', 1, 'Completed');
SET IDENTITY_INSERT dbo.SalesTransactions OFF;

SET IDENTITY_INSERT dbo.SalesTransactionItems ON;
INSERT INTO dbo.SalesTransactionItems (SalesTransactionItemId, SalesTransactionId, OrganizationId, LineNumber, ProductId, Quantity, UnitPrice, IsReturn) VALUES
 (1, 1, 1, 1, 1, 2, 25, 0), (2, 1, 1, 2, 2, 1, 50, 0), (3, 2, 1, 1, 1, 1, 50, 0), (4, 3, 1, 1, 1, 4, 50, 0), (5, 4, 1, 1, 1, 1, 40, 0), (6, 5, 1, 1, 1, 1, 60, 0), (7, 6, 1, 1, 1, 1, 100, 0),
 (8, 7, 1, 1, 1, 1, 50, 0), (9, 8, 1, 1, 1, 3, 100, 0), (10, 9, 1, 1, 1, 1, 20, 0), (11, 10, 1, 1, 1, 1, 10, 0), (12, 11, 1, 1, 1, 1, 500, 0), (13, 12, 2, 1, 3, 1, 999, 0);
SET IDENTITY_INSERT dbo.SalesTransactionItems OFF;
