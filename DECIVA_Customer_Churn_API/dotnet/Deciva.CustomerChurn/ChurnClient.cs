using System.IO.Compression;
using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Security.Cryptography;
using System.Text.Json;
using Microsoft.Extensions.Options;

namespace Deciva.CustomerChurn;

public interface IChurnClient
{
    Task<ChurnReadiness> ReadinessAsync(CancellationToken ct = default);
    /// <summary>Sends the exports. Repeating the call with the same IdempotencyKey and data returns the same run.</summary>
    Task<ChurnRun> SubmitAsync(ChurnRunRequest request, ChurnExports exports, CancellationToken ct = default);
    Task<ChurnRun> GetRunAsync(string organizationId, Guid runId, CancellationToken ct = default);
    /// <summary>Downloads predictions.csv to a temporary file and checks its SHA-256. Dispose the stream to delete the file.</summary>
    Task<Stream> DownloadPredictionsAsync(ChurnRun run, CancellationToken ct = default);
    Task<Stream> DownloadExclusionsAsync(ChurnRun run, CancellationToken ct = default);
}

public sealed class ChurnClient(HttpClient http, IOptions<ChurnApiOptions> options) : IChurnClient
{
    private static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };
    private readonly ChurnApiOptions _options = options.Value;

    public Task<ChurnReadiness> ReadinessAsync(CancellationToken ct = default) => CallAsync(async limit =>
    {
        using var response = await http.GetAsync("ready", limit);
        if (response.StatusCode is not (HttpStatusCode.OK or HttpStatusCode.ServiceUnavailable)) throw await ErrorAsync(response, limit);
        return await ReadAsync<ChurnReadiness>(response, limit);
    }, _options.Timeout, ct);

    public async Task<ChurnRun> SubmitAsync(ChurnRunRequest request, ChurnExports exports, CancellationToken ct = default)
    {
        // Compressed temporary files: the size is known, memory use stays flat, and a retry sends the same bytes.
        var files = new List<(string Name, FileStream File)>();
        try
        {
            foreach (var (name, export) in new[] { ("transactions", exports.Transactions), ("customers", exports.Customers), ("products", exports.Products) })
            {
                var file = TemporaryFile(); files.Add((name, file));
                await using (var gzip = new GZipStream(file, CompressionLevel.Fastest, leaveOpen: true)) await export(gzip, ct);
                file.Position = 0;
            }
            using var form = new MultipartFormDataContent
            {
                { new StringContent(request.AsOfDate.ToString("yyyy-MM-dd")), "as_of_date" }, { new StringContent(request.HistoryStart.ToString("yyyy-MM-dd")), "history_start" }
            };
            foreach (var (name, file) in files)
            {
                var part = new StreamContent(file, 1 << 16); part.Headers.ContentType = new MediaTypeHeaderValue("application/gzip");
                form.Add(part, name, name + ".csv.gz");
            }
            return await CallAsync(async limit =>
            {
                using var message = Message(HttpMethod.Post, "v1/churn/runs", request.OrganizationId);
                message.Headers.Add("Idempotency-Key", request.IdempotencyKey);
                message.Content = form;
                using var response = await http.SendAsync(message, limit);
                return response.IsSuccessStatusCode ? await ReadAsync<ChurnRun>(response, limit) : throw await ErrorAsync(response, limit);
            }, _options.UploadTimeout, ct);
        }
        finally { foreach (var (_, file) in files) await file.DisposeAsync(); }
    }

    public Task<ChurnRun> GetRunAsync(string organizationId, Guid runId, CancellationToken ct = default) => CallAsync(async limit =>
    {
        using var message = Message(HttpMethod.Get, $"v1/churn/runs/{runId}", organizationId);
        using var response = await http.SendAsync(message, limit);
        return response.IsSuccessStatusCode ? await ReadAsync<ChurnRun>(response, limit) : throw await ErrorAsync(response, limit);
    }, _options.Timeout, ct);

    public Task<Stream> DownloadPredictionsAsync(ChurnRun run, CancellationToken ct = default) =>
        DownloadAsync(run, "predictions.csv", run.Predictions?.Sha256 ?? throw new InvalidOperationException("The run has no predictions."), ct);

    public Task<Stream> DownloadExclusionsAsync(ChurnRun run, CancellationToken ct = default) => DownloadAsync(run, "exclusions.csv", null, ct);

    private Task<Stream> DownloadAsync(ChurnRun run, string name, string? sha256, CancellationToken ct) => CallAsync<Stream>(async limit =>
    {
        using var message = Message(HttpMethod.Get, $"v1/churn/runs/{run.RunId}/{name}", run.OrganizationId);
        using var response = await http.SendAsync(message, HttpCompletionOption.ResponseHeadersRead, limit);
        if (!response.IsSuccessStatusCode) throw await ErrorAsync(response, limit);
        var file = TemporaryFile();
        try
        {
            await response.Content.CopyToAsync(file, limit);
            file.Position = 0;
            if (sha256 is not null && !Convert.ToHexString(await SHA256.HashDataAsync(file, limit)).Equals(sha256, StringComparison.OrdinalIgnoreCase))
                throw new ChurnApiException("DOWNLOAD_DAMAGED", $"{name} does not match its SHA-256.");
            file.Position = 0;
            return file;
        }
        catch { await file.DisposeAsync(); throw; }
    }, _options.UploadTimeout, ct);

    private static FileStream TemporaryFile() => new(Path.Combine(Path.GetTempPath(), "deciva-churn-" + Guid.NewGuid().ToString("N")), FileMode.CreateNew,
        FileAccess.ReadWrite, FileShare.None, 1 << 16, FileOptions.Asynchronous | FileOptions.DeleteOnClose);

    private static HttpRequestMessage Message(HttpMethod method, string path, string organizationId)
    {
        var message = new HttpRequestMessage(method, path);
        message.Headers.Add("X-Organization-Id", organizationId);
        return message;
    }

    private static async Task<T> CallAsync<T>(Func<CancellationToken, Task<T>> call, TimeSpan timeout, CancellationToken ct)
    {
        using var limit = CancellationTokenSource.CreateLinkedTokenSource(ct);
        limit.CancelAfter(timeout);
        try { return await call(limit.Token); }
        catch (OperationCanceledException e) when (!ct.IsCancellationRequested) { throw new ChurnApiException("TIMEOUT", $"No answer within {timeout}.", inner: e); }
        catch (Exception e) when (e is HttpRequestException or IOException) { throw new ChurnApiException("UNREACHABLE", "The churn service cannot be reached.", inner: e); }
    }

    private static async Task<T> ReadAsync<T>(HttpResponseMessage response, CancellationToken ct) =>
        await response.Content.ReadFromJsonAsync<T>(Json, ct) ?? throw new ChurnApiException("INVALID_ANSWER", "The service sent an empty answer.");

    private static async Task<ChurnApiException> ErrorAsync(HttpResponseMessage response, CancellationToken ct)
    {
        string code = "HTTP_" + (int)response.StatusCode, message = response.ReasonPhrase ?? "";
        try
        {
            var error = (await response.Content.ReadFromJsonAsync<JsonElement>(ct)).GetProperty("error");
            (code, message) = (error.GetProperty("code").GetString()!, error.GetProperty("message").GetString()!);
        }
        catch (Exception e) when (e is JsonException or KeyNotFoundException or InvalidOperationException or NotSupportedException) { }
        return new ChurnApiException(code, message, (int)response.StatusCode, response.Headers.RetryAfter?.Delta);
    }
}
