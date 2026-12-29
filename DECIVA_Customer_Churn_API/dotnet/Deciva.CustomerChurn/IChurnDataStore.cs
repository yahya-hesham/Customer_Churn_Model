namespace Deciva.CustomerChurn;

/// <summary>Your database code. Every method must filter by organizationId. See docs/BACKEND_INTEGRATION.md.</summary>
public interface IChurnDataStore
{
    /// <summary>First day of continuous sales history stored for the organization. Null: churn scoring is not possible yet.</summary>
    Task<DateOnly?> GetHistoryStartAsync(string organizationId, CancellationToken ct);

    /// <summary>The three exports for sales from historyStart to asOfDate. Export ALL customers with sales, never a subset.</summary>
    ChurnExports CreateExports(string organizationId, DateOnly historyStart, DateOnly asOfDate);

    /// <summary>An unfinished attempt for this date, with its idempotency key. Null: start a new one.</summary>
    Task<ChurnAttempt?> FindOpenAttemptAsync(string organizationId, DateOnly asOfDate, CancellationToken ct);

    /// <summary>Insert the attempt BEFORE the upload, so that a crash does not lose the key.</summary>
    Task SaveAttemptAsync(ChurnAttempt attempt, CancellationToken ct);

    /// <summary>Record the service's run ID, status, counts, warnings and error. Called at submission and at the end.</summary>
    Task RecordRunAsync(ChurnAttempt attempt, ChurnRun run, CancellationToken ct);

    /// <summary>Close the attempt after a permanent error, for example rejected data. Never touches active results.</summary>
    Task FailAttemptAsync(ChurnAttempt attempt, string code, string message, CancellationToken ct);

    /// <summary>
    /// Stage all rows, map external to internal customer IDs, compare the stored count with run.Predictions.RowCount, then make the run the
    /// active one, all in ONE transaction. Throw on any problem: the previous active run must stay active.
    /// </summary>
    Task ActivateAsync(ChurnAttempt attempt, ChurnRun run, IAsyncEnumerable<ChurnPrediction> predictions, IAsyncEnumerable<ChurnExclusion> exclusions, CancellationToken ct);
}

public sealed record ChurnAttempt(string OrganizationId, DateOnly AsOfDate, DateOnly HistoryStart, string IdempotencyKey, Guid? RunId = null);
