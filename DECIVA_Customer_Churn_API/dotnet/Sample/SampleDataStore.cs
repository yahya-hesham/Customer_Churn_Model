using Deciva.CustomerChurn;

namespace Sample;

/// <summary>
/// DEMONSTRATION ONLY: keeps everything in memory and reads the exports from the examples folder.
/// It shows the rules an EF Core / SqlBulkCopy class must follow. It is not a database integration.
/// </summary>
public sealed class SampleDataStore(SampleState state) : IChurnDataStore
{
    public Task<DateOnly?> GetHistoryStartAsync(string organizationId, CancellationToken ct) => Task.FromResult<DateOnly?>(state.HistoryStart);

    public ChurnExports CreateExports(string organizationId, DateOnly historyStart, DateOnly asOfDate) =>
        new(Copy("transactions"), Copy("customers"), Copy("products"));

    private ChurnExport Copy(string name) => async (destination, ct) =>
    {
        await using var file = File.OpenRead(Path.Combine(state.ExamplesFolder, $"sample_{name}.csv"));
        await file.CopyToAsync(destination, ct);
    };

    public Task<ChurnAttempt?> FindOpenAttemptAsync(string organizationId, DateOnly asOfDate, CancellationToken ct)
    {
        lock (state) return Task.FromResult(state.OpenAttempts.GetValueOrDefault((organizationId, asOfDate)));
    }

    public Task SaveAttemptAsync(ChurnAttempt attempt, CancellationToken ct)
    {
        lock (state) state.OpenAttempts[(attempt.OrganizationId, attempt.AsOfDate)] = attempt;
        return Task.CompletedTask;
    }

    public Task RecordRunAsync(ChurnAttempt attempt, ChurnRun run, CancellationToken ct)
    {
        lock (state)
        {
            state.OpenAttempts[(attempt.OrganizationId, attempt.AsOfDate)] = attempt;
            state.Runs[run.RunId] = run;
        }
        return Task.CompletedTask;
    }

    public Task FailAttemptAsync(ChurnAttempt attempt, string code, string message, CancellationToken ct)
    {
        lock (state) state.OpenAttempts.Remove((attempt.OrganizationId, attempt.AsOfDate));
        return Task.CompletedTask;
    }

    public async Task ActivateAsync(ChurnAttempt attempt, ChurnRun run, IAsyncEnumerable<ChurnPrediction> predictions, IAsyncEnumerable<ChurnExclusion> exclusions, CancellationToken ct)
    {
        var staged = new Dictionary<string, ChurnPrediction>(StringComparer.Ordinal);
        await foreach (var p in predictions.WithCancellation(ct)) staged.Add(p.CustomerId, p); // throws on a duplicate or an invalid row
        var skipped = new List<ChurnExclusion>();
        await foreach (var e in exclusions.WithCancellation(ct)) skipped.Add(e);
        if (staged.Count != run.Predictions!.RowCount) throw new InvalidOperationException("Row count differs.");
        lock (state) // stands for COMMIT: readers see the old complete result or the new complete result
        {
            var current = state.Active.GetValueOrDefault(run.OrganizationId);
            if (current is null || current.Run.AsOfDate <= run.AsOfDate) state.Active[run.OrganizationId] = new(run, staged, skipped);
            state.OpenAttempts.Remove((attempt.OrganizationId, attempt.AsOfDate));
        }
    }
}

public sealed record ActiveResult(ChurnRun Run, IReadOnlyDictionary<string, ChurnPrediction> Predictions, IReadOnlyList<ChurnExclusion> Exclusions);

public sealed class SampleState
{
    public string ExamplesFolder { get; set; } = "examples";
    public DateOnly HistoryStart { get; set; } = new(2020, 3, 27);
    public Dictionary<(string, DateOnly), ChurnAttempt> OpenAttempts { get; } = [];
    public Dictionary<Guid, ChurnRun> Runs { get; } = [];
    public Dictionary<string, ActiveResult> Active { get; } = [];
}
