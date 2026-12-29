using System.Globalization;
using System.Runtime.CompilerServices;
using System.Text;

namespace Deciva.CustomerChurn;

/// <summary>Small RFC 4180 reader and writer. Reads one record at a time, so large files do not fill the memory.</summary>
public static class ChurnCsv
{
    public static readonly string[] PredictionHeader = ["organization_id", "run_id", "customer_id", "as_of_date", "horizon_days", "churn_probability",
        "predicted_churn", "risk_tier", "model_version", "threshold_version"];
    public static readonly string[] ExclusionHeader = ["customer_id", "reason"];

    public static string Line(params object?[] values) => string.Join(',', values.Select(Field)) + "\n";

    private static string Field(object? value)
    {
        var text = value switch
        {
            null => "",
            DateOnly d => d.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
            bool b => b ? "1" : "0",
            IFormattable f => f.ToString(null, CultureInfo.InvariantCulture),
            _ => value.ToString()!
        };
        return text.AsSpan().IndexOfAny(",\"\r\n") >= 0 ? "\"" + text.Replace("\"", "\"\"") + "\"" : text;
    }

    public static async IAsyncEnumerable<ChurnPrediction> ReadPredictionsAsync(Stream csv, [EnumeratorCancellation] CancellationToken ct = default)
    {
        await foreach (var f in ReadAsync(csv, PredictionHeader, ct))
            yield return new ChurnPrediction(f[0], Guid.Parse(f[1]), f[2], DateOnly.ParseExact(f[3], "yyyy-MM-dd", CultureInfo.InvariantCulture),
                int.Parse(f[4], CultureInfo.InvariantCulture), decimal.Parse(f[5], CultureInfo.InvariantCulture),
                f[6] switch { "1" => true, "0" => false, _ => throw new FormatException("predicted_churn must be 0 or 1") }, f[7], f[8], f[9]);
    }

    public static async IAsyncEnumerable<ChurnExclusion> ReadExclusionsAsync(Stream csv, [EnumeratorCancellation] CancellationToken ct = default)
    {
        await foreach (var f in ReadAsync(csv, ExclusionHeader, ct)) yield return new ChurnExclusion(f[0], f[1]);
    }

    private static async IAsyncEnumerable<string[]> ReadAsync(Stream csv, string[] header, [EnumeratorCancellation] CancellationToken ct)
    {
        using var reader = new StreamReader(csv, new UTF8Encoding(false, true), leaveOpen: true);
        var fields = new List<string>(); var field = new StringBuilder(); var buffer = new char[65536];
        bool quoted = false, wasQuote = false, any = false, first = true; int read;
        while ((read = await reader.ReadAsync(buffer, ct)) > 0)
        {
            for (var i = 0; i < read; i++)
            {
                var c = buffer[i];
                if (quoted)
                {
                    if (wasQuote)
                    {
                        wasQuote = false;
                        if (c == '"') { field.Append('"'); continue; }
                        quoted = false; // the previous quote closed the field; handle c below
                    }
                    else if (c == '"') { wasQuote = true; continue; }
                    else { field.Append(c); continue; }
                }
                if (c == '"' && field.Length == 0) { quoted = true; any = true; }
                else if (c == ',') { fields.Add(field.ToString()); field.Clear(); any = true; }
                else if (c == '\n')
                {
                    if (!any && field.Length == 0) continue;
                    var record = Finish(); if (record is not null) yield return record;
                }
                else if (c != '\r') { field.Append(c); any = true; }
            }
        }
        if (quoted && !wasQuote) throw new FormatException("The CSV ends inside a quoted field.");
        if (any) { var record = Finish(); if (record is not null) yield return record; }
        if (first) throw new FormatException("The CSV is empty.");

        string[]? Finish()
        {
            fields.Add(field.ToString()); field.Clear(); any = false;
            var record = fields.ToArray(); fields.Clear();
            if (record.Length != header.Length) throw new FormatException($"A CSV row has {record.Length} fields, {header.Length} expected.");
            if (!first) return record;
            first = false;
            return record.SequenceEqual(header) ? null : throw new FormatException("Unexpected CSV header: " + string.Join(',', record));
        }
    }
}
