# Starts the Python service with a synthetic test model and a temporary data folder, then runs the .NET tests and the sample against it.
# Needs .venv (see README.md) and the .NET SDK 8 or newer.   powershell -ExecutionPolicy Bypass -File run_dotnet_tests.ps1
# -RealModel uses the approved model in model/ instead.
param([string]$Python = "$PSScriptRoot\.venv\Scripts\python.exe", [string]$Dotnet = "dotnet", [int]$Port = 8055, [switch]$RealModel)
$ErrorActionPreference = "Stop"
$temp = Join-Path ([IO.Path]::GetTempPath()) ("deciva-churn-test-" + [guid]::NewGuid())
$key = "dotnet-test-" + [guid]::NewGuid().ToString("N"); $url = "http://127.0.0.1:$Port"
$vars = @{ DECIVA_CHURN_API_KEYS = $key; DECIVA_CHURN_HOST = "127.0.0.1"; DECIVA_CHURN_PORT = "$Port"; DECIVA_CHURN_DATA_DIR = "$temp\data"; DECIVA_CHURN_MODEL_DIR = "$temp\model"
           DECIVA_CHURN_ALLOW_TEST_MODEL = "1"; CHURN_API_URL = $url; CHURN_API_KEY = $key; CHURN_EXAMPLES = "$PSScriptRoot\examples"
           ChurnApi__BaseUrl = $url; ChurnApi__ApiKey = $key; ChurnApi__AllowTestModel = "true"; ChurnApi__PollInterval = "00:00:00.5" }
if ($RealModel) { $vars.DECIVA_CHURN_MODEL_DIR = "$PSScriptRoot\model"; $vars.DECIVA_CHURN_ALLOW_TEST_MODEL = "0"; $vars.ChurnApi__AllowTestModel = "false" }
$filter = if ($RealModel) { "FullyQualifiedName!~Synthetic_model_is_refused" } else { "FullyQualifiedName~." }   # that test needs the synthetic model
$server = $null; $code = 1
try {
    foreach ($k in $vars.Keys) { Set-Item "Env:$k" $vars[$k] }
    if (-not $RealModel) { & $Python "$PSScriptRoot\tests\fixture_model.py" "$temp\model" | Out-Null }
    if (-not $RealModel -and $LASTEXITCODE -ne 0) { throw "The test model could not be created" }
    $server = Start-Process $Python "run.py" -WorkingDirectory $PSScriptRoot -PassThru -WindowStyle Hidden
    $ready = $false
    foreach ($i in 1..120) {
        if ($server.HasExited) { throw "The Python service did not start" }
        try { Invoke-RestMethod "$url/ready" | Out-Null; $ready = $true; break } catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $ready) { throw "The Python service is not ready" }
    & $Dotnet test "$PSScriptRoot\dotnet\Deciva.CustomerChurn.sln" --logger "console;verbosity=normal" --filter $filter
    $code = $LASTEXITCODE
    if ($code -eq 0) { & $Dotnet run --no-build --project "$PSScriptRoot\dotnet\Sample" -- "$PSScriptRoot\examples"; $code = $LASTEXITCODE }
} finally {
    if ($server -and -not $server.HasExited) { taskkill /F /T /PID $server.Id | Out-Null; Start-Sleep -Milliseconds 500 }
    foreach ($k in $vars.Keys) { Remove-Item "Env:$k" -ErrorAction SilentlyContinue }
    if (Test-Path $temp) { Remove-Item -Recurse -Force $temp -ErrorAction SilentlyContinue }
}
exit $code
