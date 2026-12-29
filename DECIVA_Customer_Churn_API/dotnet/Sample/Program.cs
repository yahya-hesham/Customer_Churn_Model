// dotnet run --project dotnet/Sample -- <examples folder>      ChurnApi__ApiKey must be set.
using Deciva.CustomerChurn;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Sample;

var builder = Host.CreateApplicationBuilder(new HostApplicationBuilderSettings { ContentRootPath = AppContext.BaseDirectory });
var state = new SampleState { ExamplesFolder = args.Length > 0 ? args[0] : "examples" };
builder.Services.AddSingleton(state);
builder.Services.AddCustomerChurn(builder.Configuration);
builder.Services.AddChurnRefresh<SampleDataStore>();
using var host = builder.Build();
using var scope = host.Services.CreateScope();

// In the real backend the organization comes from the signed-in user or the job, and the date from the scheduler.
var result = await scope.ServiceProvider.GetRequiredService<ChurnRefresher>().RefreshAsync("demo-company", new DateOnly(2020, 9, 22));
Console.WriteLine($"{result.Outcome} {result.Reason}");
if (result.Outcome != ChurnRefreshOutcome.Activated) return 1;
var c = result.Run!.Counts!;
Console.WriteLine($"Model {result.Run.Model.ModelVersion}{(result.Run.Model.IsTestFixture ? "  <-- SYNTHETIC TEST MODEL, the scores mean nothing" : "")}");
Console.WriteLine($"Scored {c.CustomersScored} of {c.CustomersKnown} customers. Not scored: {string.Join(", ", c.ExcludedByReason.Select(x => $"{x.Key} {x.Value}"))}");
foreach (var p in state.Active["demo-company"].Predictions.Values.OrderByDescending(p => p.ChurnProbability).Take(3)) Console.WriteLine($"{p.CustomerId}  {p.ChurnProbability}  {p.RiskTier}");
return 0;
