using System.Text;
using Deciva.CustomerChurn;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Diagnostics.HealthChecks;
using Sample;

namespace Tests;

/// <summary>Against a real Flask process started by run_dotnet_tests.ps1, with the synthetic fixture model.</summary>
public sealed class LiveTests : IDisposable
{
    private static readonly DateOnly AsOf = new(2020, 9, 22);
    private readonly SampleState _state = new() { ExamplesFolder = Env("CHURN_EXAMPLES") };
    private readonly ServiceProvider _services;

    private static string Env(string name) => Environment.GetEnvironmentVariable(name) ?? throw new InvalidOperationException($"Run run_dotnet_tests.ps1 ({name} is not set).");

    public LiveTests() => _services = Build(Env("CHURN_API_KEY"));
    public void Dispose() => _services.Dispose();

    private ServiceProvider Build(string key, string? url = null, bool allowTest = true)
    {
        var configuration = new ConfigurationBuilder().AddInMemoryCollection(new Dictionary<string, string?>
        {
            ["ChurnApi:BaseUrl"] = url ?? Env("CHURN_API_URL"), ["ChurnApi:ApiKey"] = key, ["ChurnApi:PollInterval"] = "00:00:00.2",
            ["ChurnApi:Timeout"] = "00:00:10", ["ChurnApi:AllowTestModel"] = allowTest.ToString()
        }).Build();
        var services = new ServiceCollection();
        services.AddLogging(); services.AddSingleton(_state);
        services.AddCustomerChurn(configuration).AddChurnRefresh<SampleDataStore>();
        return services.BuildServiceProvider();
    }

    private static string NewOrganization() => "org-" + Guid.NewGuid().ToString("N");
    private IChurnClient Client => _services.GetRequiredService<IChurnClient>();

    [Fact]
    public async Task Refresh_activates_a_complete_verified_result()
    {
        var org = NewOrganization();
        var result = await _services.GetRequiredService<ChurnRefresher>().RefreshAsync(org, AsOf);
        Assert.Equal(ChurnRefreshOutcome.Activated, result.Outcome);
        var active = _state.Active[org];
        Assert.Equal(50, active.Predictions.Count);
        Assert.Equal(10, active.Exclusions.Count);
        Assert.Contains("00000007", active.Predictions.Keys);
        Assert.All(active.Predictions.Values, p => Assert.InRange(p.ChurnProbability, 0m, 1m));
        Assert.Equal(result.Run!.Counts!.PredictedChurn, active.Predictions.Values.Count(p => p.PredictedChurn));
        Assert.Empty(_state.OpenAttempts);
    }

    [Fact]
    public async Task Repeated_submission_returns_the_same_run_and_other_organizations_cannot_read_it()
    {
        var org = NewOrganization();
        var store = _services.GetRequiredService<IChurnDataStore>();
        var request = new ChurnRunRequest(org, AsOf, AsOf.AddDays(-179), "key-1");
        var first = await Client.SubmitAsync(request, store.CreateExports(org, request.HistoryStart, AsOf));
        var again = await Client.SubmitAsync(request, store.CreateExports(org, request.HistoryStart, AsOf));
        Assert.Equal(first.RunId, again.RunId);
        var e = await Assert.ThrowsAsync<ChurnApiException>(() => Client.GetRunAsync(NewOrganization(), first.RunId));
        Assert.Equal(("RUN_NOT_FOUND", 404), (e.Code, e.StatusCode));
    }

    [Fact]
    public async Task Rejected_data_keeps_the_previous_result()
    {
        var org = NewOrganization();
        await _services.GetRequiredService<ChurnRefresher>().RefreshAsync(org, AsOf);
        var before = _state.Active[org];
        var folder = Directory.CreateTempSubdirectory("churn-bad-").FullName;
        foreach (var name in new[] { "customers", "products" }) File.Copy(Path.Combine(Env("CHURN_EXAMPLES"), $"sample_{name}.csv"), Path.Combine(folder, $"sample_{name}.csv"));
        var lines = File.ReadAllLines(Path.Combine(Env("CHURN_EXAMPLES"), "sample_transactions.csv"));
        lines[1] = lines[1].Replace("2020-", "2020/");
        File.WriteAllLines(Path.Combine(folder, "sample_transactions.csv"), lines);
        _state.ExamplesFolder = folder;
        var result = await _services.GetRequiredService<ChurnRefresher>().RefreshAsync(org, AsOf);
        Assert.Equal(ChurnRefreshOutcome.Rejected, result.Outcome);
        Assert.StartsWith("INVALID_TRANSACTIONS", result.Reason);
        Assert.Same(before, _state.Active[org]);
        Directory.Delete(folder, true);
    }

    [Fact]
    public async Task Interrupted_refresh_continues_the_same_run()
    {
        var org = NewOrganization();
        var refresher = _services.GetRequiredService<ChurnRefresher>();
        using var stop = new CancellationTokenSource();
        var watch = Task.Run(async () => { while (!_state.OpenAttempts.Values.ToArray().Any(a => a.OrganizationId == org && a.RunId is not null)) await Task.Delay(5); stop.Cancel(); });
        await Assert.ThrowsAnyAsync<OperationCanceledException>(() => refresher.RefreshAsync(org, AsOf, stop.Token));
        await watch;
        var id = _state.OpenAttempts[(org, AsOf)].RunId;
        Assert.False(_state.Active.ContainsKey(org));
        var result = await refresher.RefreshAsync(org, AsOf);
        Assert.Equal((ChurnRefreshOutcome.Activated, id), (result.Outcome, result.Run!.RunId));
    }

    [Fact]
    public async Task Short_history_is_not_sent()
    {
        _state.HistoryStart = AsOf.AddDays(-178);
        Assert.Equal(ChurnRefreshOutcome.NotEnoughHistory, (await _services.GetRequiredService<ChurnRefresher>().RefreshAsync(NewOrganization(), AsOf)).Outcome);
    }

    [Fact]
    public async Task Synthetic_model_is_refused_by_default()
    {
        using var strict = Build(Env("CHURN_API_KEY"), allowTest: false);
        var result = await strict.GetRequiredService<ChurnRefresher>().RefreshAsync(NewOrganization(), AsOf);
        Assert.Equal(ChurnRefreshOutcome.Rejected, result.Outcome);
        Assert.StartsWith("TEST_MODEL", result.Reason);
        Assert.Empty(_state.Active);
    }

    [Fact]
    public async Task Health_check_wrong_key_and_unreachable_service()
    {
        var health = await _services.GetRequiredService<HealthCheckService>().CheckHealthAsync();
        Assert.Equal(HealthStatus.Healthy, health.Status);
        using var wrong = Build("wrong-key-0123456789");
        var e = await Assert.ThrowsAsync<ChurnApiException>(() => wrong.GetRequiredService<IChurnClient>().GetRunAsync("a", Guid.NewGuid()));
        Assert.Equal(("UNAUTHORIZED", 401), (e.Code, e.StatusCode));
        using var gone = Build("any-key-0123456789", "http://127.0.0.1:9");
        Assert.Equal(HealthStatus.Unhealthy, (await gone.GetRequiredService<HealthCheckService>().CheckHealthAsync()).Status);
    }
}

public sealed class OfflineTests
{
    private static readonly Guid Id = Guid.NewGuid();
    private static readonly string Header = string.Join(',', ChurnCsv.PredictionHeader) + "\n";
    private static readonly ChurnRun Run = new(Id, "o", "succeeded", new(2020, 9, 22), new(2020, 3, 27), default, null, null, new("m", "t", .5, .25, 90, 180, "", false),
        new(0, 0, 0, 0, 0, 0, 2, 2, 0, new Dictionary<string, long>(), 2, 1, new(1, 0, 1)), [], new(2, ""), null, "");

    private static string Row(string customer, string org = "o", string score = "0.5", string tier = "High", string model = "m", string date = "2020-09-22") =>
        ChurnCsv.Line(org, Id, customer, date, 90, score, 1, tier, model, "t");

    private static async Task<List<ChurnPrediction>> Verify(string rows)
    {
        var list = new List<ChurnPrediction>();
        await foreach (var p in ChurnRefresher.VerifiedAsync(Run, new MemoryStream(Encoding.UTF8.GetBytes(Header + rows)), default)) list.Add(p);
        return list;
    }

    [Fact]
    public async Task Customer_ids_survive_quoting_and_leading_zeros()
    {
        var rows = await Verify(Row("007,\"a\"\né") + Row("0007"));
        Assert.Equal(["007,\"a\"\né", "0007"], rows.Select(r => r.CustomerId));
    }

    public static TheoryData<string> BadRows => new()
    {
        Row("a") + Row("a"), Row("a"), Row("a") + Row("b") + Row("c"), Row("a") + Row("b", org: "x"), Row("a") + Row("b", score: "1.2"),
        Row("a") + Row("b", tier: "Critical"), Row("a") + Row("b", model: "other"), Row("a") + Row("b", date: "2020-09-21"), Row("a") + Row("b", score: "x"), Row("a") + "1,2\n", Row("a") + Row("")
    };

    [Theory, MemberData(nameof(BadRows))]
    public async Task Invalid_results_are_refused(string rows) => await Assert.ThrowsAsync<InvalidChurnResultException>(() => Verify(rows));
}
