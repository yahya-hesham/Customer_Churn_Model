using System.Runtime.CompilerServices;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;

namespace Deciva.CustomerChurn;

public enum ChurnRefreshOutcome { Activated, NotEnoughHistory, Rejected }

public sealed record ChurnRefreshResult(ChurnRefreshOutcome Outcome, ChurnRun? Run, string? Reason);

/// <summary>
/// One refresh for one organization: export, submit, save the run ID, poll, download, verify, activate.
/// Safe to call again after a crash or an exception: it continues the open attempt.
/// </summary>
public sealed class ChurnRefresher(IChurnClient client, IChurnDataStore store, IOptions<ChurnApiOptions> options, ILogger<ChurnRefresher> logger)
{
    public const int LookbackDays = 180;
    private readonly ChurnApiOptions _options = options.Value;

    public async Task<ChurnRefreshResult> RefreshAsync(string organizationId, DateOnly asOfDate, CancellationToken ct = default)
    {
        var historyStart = await store.GetHistoryStartAsync(organizationId, ct);
        var firstNeeded = asOfDate.AddDays(-(LookbackDays - 1));
        if (historyStart is null || historyStart > firstNeeded)
            return new(ChurnRefreshOutcome.NotEnoughHistory, null, $"Sales history must start on {firstNeeded:yyyy-MM-dd} or earlier.");

        var attempt = await store.FindOpenAttemptAsync(organizationId, asOfDate, ct);
        if (attempt is null)
        {
            attempt = new ChurnAttempt(organizationId, asOfDate, firstNeeded, Guid.NewGuid().ToString("N"));
            await store.SaveAttemptAsync(attempt, ct);
        }
        try
        {
            ChurnRun run;
            if (attempt.RunId is { } known) run = await client.GetRunAsync(organizationId, known, ct);
            else
            {
                run = await SubmitAsync(attempt, ct);
                Check(attempt, run);
                attempt = attempt with { RunId = run.RunId };
                await store.RecordRunAsync(attempt, run, ct);
            }
            run = await WaitAsync(attempt, run, ct);
            Check(attempt, run);
            await store.RecordRunAsync(attempt, run, ct);
            if (run.Status != "succeeded") return await RejectAsync(attempt, run, run.Error?.Code ?? run.Status.ToUpperInvariant(), run.Error?.Message ?? "The results are no longer available.");
            if (run.Model.IsTestFixture && !_options.AllowTestModel) return await RejectAsync(attempt, run, "TEST_MODEL", "The service runs a synthetic test model.");

            await using var predictions = await client.DownloadPredictionsAsync(run, ct);
            await using var exclusions = await client.DownloadExclusionsAsync(run, ct);
            await store.ActivateAsync(attempt, run, VerifiedAsync(run, predictions, ct), ChurnCsv.ReadExclusionsAsync(exclusions, ct), ct);
            logger.LogInformation("Churn run {RunId} is active for organization {OrganizationId}: {Count} customers", run.RunId, organizationId, run.Predictions!.RowCount);
            return new(ChurnRefreshOutcome.Activated, run, null);
        }
        catch (ChurnApiException e) when (e.StatusCode is 400 or 404 or 409 or 410 or 413)
        {
            return await RejectAsync(attempt, null, e.Code, e.Message); // repeating the same request cannot help
        }
        catch (InvalidChurnResultException e)
        {
            return await RejectAsync(attempt, null, "INVALID_RESULT", e.Message);
        }
    }

    private async Task<ChurnRefreshResult> RejectAsync(ChurnAttempt attempt, ChurnRun? run, string code, string message)
    {
        logger.LogWarning("Churn refresh for organization {OrganizationId} was rejected: {Code}", attempt.OrganizationId, code);
        await store.FailAttemptAsync(attempt, code, message, CancellationToken.None);
        return new(ChurnRefreshOutcome.Rejected, run, $"{code}: {message}");
    }

    private async Task<ChurnRun> SubmitAsync(ChurnAttempt attempt, CancellationToken ct)
    {
        var deadline = DateTimeOffset.UtcNow + _options.BusyTimeout;
        while (true)
        {
            try
            {
                return await client.SubmitAsync(new(attempt.OrganizationId, attempt.AsOfDate, attempt.HistoryStart, attempt.IdempotencyKey),
                    store.CreateExports(attempt.OrganizationId, attempt.HistoryStart, attempt.AsOfDate), ct);
            }
            catch (ChurnApiException e) when (e.StatusCode is 429 or 503 && DateTimeOffset.UtcNow < deadline)
            {
                await Task.Delay(e.RetryAfter ?? _options.PollInterval, ct);
            }
        }
    }

    private async Task<ChurnRun> WaitAsync(ChurnAttempt attempt, ChurnRun run, CancellationToken ct)
    {
        var deadline = DateTimeOffset.UtcNow + _options.RunTimeout;
        while (!run.IsFinished)
        {
            if (DateTimeOffset.UtcNow > deadline) throw new ChurnApiException("RUN_TIMEOUT", $"Run {run.RunId} is still {run.Status}. The next refresh continues it.");
            await Task.Delay(_options.PollInterval, ct);
            run = await client.GetRunAsync(attempt.OrganizationId, run.RunId, ct);
        }
        return run;
    }

    private static void Check(ChurnAttempt attempt, ChurnRun run)
    {
        if (run.OrganizationId != attempt.OrganizationId || run.AsOfDate != attempt.AsOfDate || (attempt.RunId is { } id && id != run.RunId))
            throw new InvalidChurnResultException("The run belongs to another organization, date or run ID.");
    }

    /// <summary>Checks every row while it streams into the store. A failure stops ActivateAsync before it commits.</summary>
    internal static async IAsyncEnumerable<ChurnPrediction> VerifiedAsync(ChurnRun run, Stream csv, [EnumeratorCancellation] CancellationToken ct)
    {
        var seen = new HashSet<string>(StringComparer.Ordinal);
        await using var rows = ChurnCsv.ReadPredictionsAsync(csv, ct).GetAsyncEnumerator(ct);
        while (true)
        {
            try { if (!await rows.MoveNextAsync()) break; }
            catch (FormatException e) { throw new InvalidChurnResultException(e.Message); }
            var p = rows.Current;
            if (p.OrganizationId != run.OrganizationId || p.RunId != run.RunId || p.AsOfDate != run.AsOfDate || p.HorizonDays != run.Model.HorizonDays
                || p.ModelVersion != run.Model.ModelVersion || p.ThresholdVersion != run.Model.ThresholdVersion)
                throw new InvalidChurnResultException("A prediction row does not belong to this run.");
            if (p.CustomerId.Length == 0 || p.ChurnProbability is < 0 or > 1 || p.RiskTier is not ("High" or "Medium" or "Low"))
                throw new InvalidChurnResultException("A prediction row has an invalid value.");
            if (!seen.Add(p.CustomerId)) throw new InvalidChurnResultException("A customer appears twice.");
            yield return p;
        }
        if (seen.Count != run.Predictions!.RowCount || seen.Count != run.Counts!.CustomersEligible)
            throw new InvalidChurnResultException($"{seen.Count} rows received, {run.Predictions.RowCount} expected.");
    }
}

public sealed class InvalidChurnResultException(string message) : Exception(message);
