/* DECIVA - Customer Churn: example queries (SQL Server 2019 or later).
   Reference only. Not run against a live SQL Server. Every query takes @OrganizationId from the authenticated context. */

/* ---------- 1. Choose the date --------------------------------------------------------------------------
   as_of_date = the last completely imported day. No row: scoring is not possible yet. */
SELECT o.SalesCompleteThrough AS AsOfDate, DATEADD(DAY, -179, o.SalesCompleteThrough) AS HistoryStart
FROM dbo.Organizations AS o
WHERE o.OrganizationId = @OrganizationId
  AND o.SalesHistoryStart <= DATEADD(DAY, -179, o.SalesCompleteThrough);

/* ---------- 2. Export: transactions.csv ------------------------------------------------------------------
   All customers, not a selection: average article prices are calculated over the whole file. */
SELECT i.SalesTransactionItemId AS transaction_line_id, c.ExternalCustomerId AS customer_id, CONVERT(CHAR(10), t.SaleDate, 23) AS transaction_date,
       p.ArticleId AS article_id, i.UnitPrice AS price, t.SalesChannelId AS sales_channel_id, i.Quantity AS quantity
FROM dbo.SalesTransactions AS t
JOIN dbo.SalesTransactionItems AS i ON i.SalesTransactionId = t.SalesTransactionId AND i.OrganizationId = t.OrganizationId
JOIN dbo.Products AS p ON p.ProductId = i.ProductId AND p.OrganizationId = i.OrganizationId
JOIN dbo.Customers AS c ON c.CustomerId = t.CustomerId AND c.OrganizationId = t.OrganizationId
WHERE t.OrganizationId = @OrganizationId
  AND t.SaleDate BETWEEN @HistoryStart AND @AsOfDate
  AND t.Status = 'Completed' AND i.IsReturn = 0;

/* ---------- 3. Export: customers.csv --------------------------------------------------------------------- */
SELECT c.ExternalCustomerId AS customer_id, c.Age AS age, c.ReceivesFashionNews AS fn, c.IsActiveForNews AS active,
       c.ClubMemberStatus AS club_member_status, c.FashionNewsFrequency AS fashion_news_frequency
FROM dbo.Customers AS c
WHERE c.OrganizationId = @OrganizationId AND c.IsDeleted = 0;

/* ---------- 4. Export: products.csv ---------------------------------------------------------------------- */
SELECT p.ArticleId AS article_id, p.ProductTypeNo AS product_type_no, p.ProductGroupName AS product_group_name,
       p.GraphicalAppearanceNo AS graphical_appearance_no, p.ColourGroupCode AS colour_group_code, p.DepartmentNo AS department_no,
       p.IndexGroupNo AS index_group_no, p.GarmentGroupNo AS garment_group_no
FROM dbo.Products AS p
WHERE p.OrganizationId = @OrganizationId;

/* ---------- 5. Save and activate a verified result, all or nothing -----------------------------------------
   #Staging (CustomerId text, ChurnProbability, PredictedChurn, RiskTier) and #ExcludedStaging (CustomerId text, Reason) were filled with
   SqlBulkCopy on the same connection. Their text column needs COLLATE Latin1_General_100_BIN2. @RowCount is predictions.row_count. */
SET XACT_ABORT ON;
BEGIN TRANSACTION;

    INSERT INTO dbo.ChurnPredictions (ChurnRunId, CustomerId, OrganizationId, ChurnProbability, PredictedChurn, RiskTier)
    SELECT @ChurnRunId, c.CustomerId, @OrganizationId, s.ChurnProbability, s.PredictedChurn, s.RiskTier
    FROM #Staging AS s
    JOIN dbo.Customers AS c ON c.OrganizationId = @OrganizationId AND c.ExternalCustomerId = s.CustomerId;

    IF @@ROWCOUNT <> @RowCount THROW 50001, 'Some predictions do not match a customer of this organization.', 1;

    INSERT INTO dbo.ChurnExclusions (ChurnRunId, CustomerId, OrganizationId, Reason)
    SELECT @ChurnRunId, c.CustomerId, @OrganizationId, s.Reason
    FROM #ExcludedStaging AS s
    JOIN dbo.Customers AS c ON c.OrganizationId = @OrganizationId AND c.ExternalCustomerId = s.CustomerId;

    -- the older run of the same date first, so that the unique index allows the new one
    UPDATE old SET IsActive = 0
    FROM dbo.ChurnRuns AS old
    JOIN dbo.ChurnRuns AS new ON new.OrganizationId = old.OrganizationId AND new.AsOfDate = old.AsOfDate AND new.HorizonDays = old.HorizonDays
    WHERE new.ChurnRunId = @ChurnRunId AND new.OrganizationId = @OrganizationId AND old.IsActive = 1 AND old.ChurnRunId <> new.ChurnRunId;

    UPDATE dbo.ChurnRuns
    SET Status = 'Succeeded', IsActive = 1, CustomersKnown = @CustomersKnown, CustomersEligible = @CustomersEligible, CustomersScored = @RowCount,
        CompletedAtUtc = SYSUTCDATETIME()
    WHERE ChurnRunId = @ChurnRunId AND OrganizationId = @OrganizationId AND Status IN ('Pending', 'Running');

    IF @@ROWCOUNT <> 1 THROW 50002, 'The run is not waiting for results.', 1;

COMMIT TRANSACTION;

/* ---------- 6. Customers to contact, highest risk first ---------------------------------------------------- */
SELECT c.CustomerId, c.ExternalCustomerId, p.ChurnProbability, p.RiskTier
FROM dbo.ChurnPredictions AS p
JOIN dbo.Customers AS c ON c.CustomerId = p.CustomerId AND c.OrganizationId = p.OrganizationId
WHERE p.OrganizationId = @OrganizationId AND p.ChurnRunId = @ChurnRunId AND c.IsDeleted = 0
ORDER BY p.ChurnProbability DESC, c.CustomerId
OFFSET @Skip ROWS FETCH NEXT @Take ROWS ONLY;

/* ---------- 7. One customer: scored, not scored (with reason), or unknown to the run ------------------------ */
SELECT c.CustomerId, p.ChurnProbability, p.RiskTier, CASE WHEN p.CustomerId IS NOT NULL THEN 'Scored' ELSE COALESCE(e.Reason, 'NOT_IN_RUN') END AS ScoringState
FROM dbo.Customers AS c
LEFT JOIN dbo.ChurnPredictions AS p ON p.ChurnRunId = @ChurnRunId AND p.CustomerId = c.CustomerId AND p.OrganizationId = c.OrganizationId
LEFT JOIN dbo.ChurnExclusions AS e ON e.ChurnRunId = @ChurnRunId AND e.CustomerId = c.CustomerId AND e.OrganizationId = c.OrganizationId
WHERE c.OrganizationId = @OrganizationId AND c.CustomerId = @CustomerId;

/* ---------- 8. Write outcomes when the 90 days are over and completely imported ------------------------------
   Run daily. Writes nothing for a run whose window is still open. */
INSERT INTO dbo.ChurnOutcomes (OrganizationId, CustomerId, AsOfDate, HorizonDays, Outcome)
SELECT r.OrganizationId, p.CustomerId, r.AsOfDate, r.HorizonDays,
       CASE WHEN c.IsDeleted = 1 THEN 'Unknown'
            WHEN EXISTS (SELECT 1 FROM dbo.SalesTransactions AS t
                         JOIN dbo.SalesTransactionItems AS i ON i.SalesTransactionId = t.SalesTransactionId AND i.OrganizationId = t.OrganizationId
                         WHERE t.OrganizationId = r.OrganizationId AND t.CustomerId = p.CustomerId AND t.Status = 'Completed' AND i.IsReturn = 0
                           AND t.SaleDate > r.AsOfDate AND t.SaleDate <= r.OutcomeEndDate) THEN 'Retained'
            ELSE 'Churned' END
FROM dbo.ChurnRuns AS r
JOIN dbo.Organizations AS o ON o.OrganizationId = r.OrganizationId
JOIN dbo.ChurnPredictions AS p ON p.ChurnRunId = r.ChurnRunId AND p.OrganizationId = r.OrganizationId
JOIN dbo.Customers AS c ON c.CustomerId = p.CustomerId AND c.OrganizationId = p.OrganizationId
WHERE r.OrganizationId = @OrganizationId AND r.IsActive = 1 AND o.SalesCompleteThrough >= r.OutcomeEndDate
  AND NOT EXISTS (SELECT 1 FROM dbo.ChurnOutcomes AS x
                  WHERE x.OrganizationId = r.OrganizationId AND x.CustomerId = p.CustomerId AND x.AsOfDate = r.AsOfDate AND x.HorizonDays = r.HorizonDays);
