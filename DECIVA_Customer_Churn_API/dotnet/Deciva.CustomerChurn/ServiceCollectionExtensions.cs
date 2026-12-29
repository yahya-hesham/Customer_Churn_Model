using System.ComponentModel.DataAnnotations;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Diagnostics.HealthChecks;
using Microsoft.Extensions.Options;

namespace Deciva.CustomerChurn;

/// <summary>Section "ChurnApi" of the configuration.</summary>
public sealed class ChurnApiOptions
{
    public const string Section = "ChurnApi";
    [Required] public Uri BaseUrl { get; set; } = null!;
    /// <summary>Never in appsettings.json. Use user secrets, or the environment variable ChurnApi__ApiKey.</summary>
    [Required, MinLength(16)] public string ApiKey { get; set; } = null!;
    public TimeSpan Timeout { get; set; } = TimeSpan.FromSeconds(15);
    public TimeSpan UploadTimeout { get; set; } = TimeSpan.FromMinutes(15);
    /// <summary>How long to repeat a submission while the service is busy or not ready.</summary>
    public TimeSpan BusyTimeout { get; set; } = TimeSpan.FromMinutes(30);
    public TimeSpan RunTimeout { get; set; } = TimeSpan.FromHours(1);
    public TimeSpan PollInterval { get; set; } = TimeSpan.FromSeconds(3);
    /// <summary>Tests only. False refuses results of the synthetic fixture model.</summary>
    public bool AllowTestModel { get; set; }
}

public static class ServiceCollectionExtensions
{
    /// <summary>Registers IChurnClient and the "churn-api" health check.</summary>
    public static IServiceCollection AddCustomerChurn(this IServiceCollection services, IConfiguration configuration)
    {
        services.AddOptions<ChurnApiOptions>().Bind(configuration.GetSection(ChurnApiOptions.Section)).ValidateDataAnnotations().ValidateOnStart();
        services.AddHttpClient<IChurnClient, ChurnClient>((provider, http) =>
        {
            var o = provider.GetRequiredService<IOptions<ChurnApiOptions>>().Value;
            http.BaseAddress = new Uri(o.BaseUrl.ToString().TrimEnd('/') + "/");
            http.Timeout = System.Threading.Timeout.InfiniteTimeSpan; // the client applies its own limit per call
            http.DefaultRequestHeaders.Add("X-API-Key", o.ApiKey);
        });
        services.AddHealthChecks().AddCheck<ChurnApiHealthCheck>("churn-api");
        return services;
    }

    /// <summary>Adds the refresher. TStore is your database code.</summary>
    public static IServiceCollection AddChurnRefresh<TStore>(this IServiceCollection services) where TStore : class, IChurnDataStore =>
        services.AddScoped<IChurnDataStore, TStore>().AddScoped<ChurnRefresher>();
}

public sealed class ChurnApiHealthCheck(IChurnClient client) : IHealthCheck
{
    public async Task<HealthCheckResult> CheckHealthAsync(HealthCheckContext context, CancellationToken ct = default)
    {
        try
        {
            var r = await client.ReadinessAsync(ct);
            return r.Status == "ready" ? HealthCheckResult.Healthy(r.Model!.ModelVersion) : HealthCheckResult.Unhealthy(r.Problem?.Code);
        }
        catch (ChurnApiException e) { return HealthCheckResult.Unhealthy(e.Message, e); }
    }
}
