/* DECIVA - Customer Churn: KPI queries (SQL Server 2019 or later). Explained in CHURN_KPIS_FOR_BACKEND.md.
   They read stored results only. None of them calls the Python service.
   @OrganizationId: from the authenticated context.   @PriorityCutoff: the team's "priority" limit, for example 0.50. */

/* K0. The run every screen uses: the newest active run. Pass its ChurnRunId as @ChurnRunId. */
SELECT TOP (1) r.ChurnRunId, r.AsOfDate, r.OutcomeEndDate, r.AIModelVersionId, r.ThresholdVersion
FROM dbo.ChurnRuns AS r
WHERE r.OrganizationId = @OrganizationId AND r.IsActive = 1 AND r.HorizonDays = 90
ORDER BY r.AsOfDate DESC;

/* K0b. The previous comparable run: same model, same threshold version. No row: show no movement. Pass as @PreviousRunId. */
SELECT TOP (1) p.ChurnRunId
FROM dbo.ChurnRuns AS r
JOIN dbo.ChurnRuns AS p ON p.OrganizationId = r.OrganizationId AND p.HorizonDays = r.HorizonDays AND p.AIModelVersionId = r.AIModelVersionId
                       AND p.ThresholdVersion = r.ThresholdVersion AND p.IsActive = 1 AND p.AsOfDate < r.AsOfDate
WHERE r.OrganizationId = @OrganizationId AND r.ChurnRunId = @ChurnRunId
ORDER BY p.AsOfDate DESC;

/* K1. Customers, coverage, priority customers, mean risk, expected churners */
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

/* K2. Risk distribution in five equal bands. Bands without customers have no row: fill them with 0 in C#. */
SELECT b.Band, COUNT(*) AS Customers, COUNT(*) * 1.0 / SUM(COUNT(*)) OVER () AS Share
FROM (SELECT CASE WHEN p.ChurnProbability >= 0.8 THEN 5 WHEN p.ChurnProbability >= 0.6 THEN 4 WHEN p.ChurnProbability >= 0.4 THEN 3
                  WHEN p.ChurnProbability >= 0.2 THEN 2 ELSE 1 END AS Band
      FROM dbo.ChurnPredictions AS p WHERE p.OrganizationId = @OrganizationId AND p.ChurnRunId = @ChurnRunId) AS b
GROUP BY b.Band
ORDER BY b.Band;

/* K3. Movement on customers scored in BOTH runs, and customers that became priority */
SELECT COUNT(*) AS MatchedCustomers, AVG(n.ChurnProbability) AS MeanRiskNow, AVG(o.ChurnProbability) AS MeanRiskBefore,
       AVG(n.ChurnProbability) - AVG(o.ChurnProbability) AS MeanRiskChange,
       SUM(CASE WHEN n.ChurnProbability >= @PriorityCutoff AND o.ChurnProbability < @PriorityCutoff THEN 1 ELSE 0 END) AS NewlyPriority,
       SUM(CASE WHEN n.ChurnProbability < @PriorityCutoff AND o.ChurnProbability >= @PriorityCutoff THEN 1 ELSE 0 END) AS NoLongerPriority
FROM dbo.ChurnPredictions AS n
JOIN dbo.ChurnPredictions AS o ON o.CustomerId = n.CustomerId AND o.OrganizationId = n.OrganizationId AND o.ChurnRunId = @PreviousRunId
WHERE n.OrganizationId = @OrganizationId AND n.ChurnRunId = @ChurnRunId;

/* K4. Segment breakdown, here by club status */
SELECT COALESCE(c.ClubMemberStatus, 'Unknown') AS Segment, COUNT(*) AS Customers,
       SUM(CASE WHEN p.ChurnProbability >= @PriorityCutoff THEN 1 ELSE 0 END) AS PriorityCustomers, AVG(p.ChurnProbability) AS MeanRisk
FROM dbo.ChurnPredictions AS p
JOIN dbo.Customers AS c ON c.CustomerId = p.CustomerId AND c.OrganizationId = p.OrganizationId
WHERE p.OrganizationId = @OrganizationId AND p.ChurnRunId = @ChurnRunId
GROUP BY COALESCE(c.ClubMemberStatus, 'Unknown')
ORDER BY Segment;

/* K5. Past spend at risk. Sales are summed to ONE row per customer BEFORE the join. */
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

/* K6. Results against reality, for a run whose 90 days are over. @Cutoff: @PriorityCutoff, or the model's decision threshold. */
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
