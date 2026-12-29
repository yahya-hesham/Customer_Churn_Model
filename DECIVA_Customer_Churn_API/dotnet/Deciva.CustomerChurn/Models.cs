using System.Text.Json;

namespace Deciva.CustomerChurn;

public sealed record ChurnModelInfo(string ModelVersion, string ThresholdVersion, double DecisionThreshold, double MediumThreshold,
    int HorizonDays, int LookbackDays, string ArtifactSha256, bool IsTestFixture);

public sealed record ChurnProblem(string Code, string Message);
public sealed record ChurnReadiness(string Status, ChurnModelInfo? Model, ChurnProblem? Problem);
public sealed record ChurnWarning(string Code, string Message, long? Count);
public sealed record ChurnRunError(string Code, string Message, JsonElement Details);
public sealed record ChurnPredictionsInfo(long RowCount, string Sha256);
public sealed record ChurnTierCounts(long High, long Medium, long Low);

public sealed record ChurnCounts(long TransactionRowsReceived, long TransactionRowsAfterAsOf, long TransactionRowsWithoutCustomer, long DuplicateTransactionRows,
    long UnitsInWindow, long CustomerRowsReceived, long CustomersKnown, long CustomersEligible, long CustomersExcluded,
    IReadOnlyDictionary<string, long> ExcludedByReason, long CustomersScored, long PredictedChurn, ChurnTierCounts ByRiskTier);

/// <summary>Status is queued, running, succeeded, failed or expired.</summary>
public sealed record ChurnRun(Guid RunId, string OrganizationId, string Status, DateOnly AsOfDate, DateOnly HistoryStart, DateTimeOffset CreatedAt,
    DateTimeOffset? FinishedAt, DateTimeOffset? ExpiresAt, ChurnModelInfo Model, ChurnCounts? Counts, IReadOnlyList<ChurnWarning> Warnings,
    ChurnPredictionsInfo? Predictions, ChurnRunError? Error, string ScoreSemantics)
{
    public bool IsFinished => Status is not ("queued" or "running");
}

/// <summary>One row of predictions.csv. CustomerId is the external text identifier, leading zeros included.</summary>
public sealed record ChurnPrediction(string OrganizationId, Guid RunId, string CustomerId, DateOnly AsOfDate, int HorizonDays,
    decimal ChurnProbability, bool PredictedChurn, string RiskTier, string ModelVersion, string ThresholdVersion);

public sealed record ChurnExclusion(string CustomerId, string Reason);

/// <summary>What to score. HistoryStart is the first day that the transactions export covers.</summary>
public sealed record ChurnRunRequest(string OrganizationId, DateOnly AsOfDate, DateOnly HistoryStart, string IdempotencyKey);

/// <summary>Writes one export as UTF-8 CSV to the stream. The client compresses it.</summary>
public delegate Task ChurnExport(Stream destination, CancellationToken cancellationToken);

public sealed record ChurnExports(ChurnExport Transactions, ChurnExport Customers, ChurnExport Products);

/// <summary>The service answered with an error, or could not be reached (StatusCode null).</summary>
public sealed class ChurnApiException(string code, string message, int? statusCode = null, TimeSpan? retryAfter = null, Exception? inner = null) : Exception($"{code}: {message}", inner)
{
    public string Code { get; } = code;
    public int? StatusCode { get; } = statusCode;
    public TimeSpan? RetryAfter { get; } = retryAfter;
}
