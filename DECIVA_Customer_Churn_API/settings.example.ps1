# Copy to settings.ps1 (not part of version control), change the key, then:  . .\settings.ps1 ; .venv\Scripts\python run.py
$env:DECIVA_CHURN_API_KEYS = "replace-with-a-long-random-key"      # at least 16 characters; several keys: a,b
$env:DECIVA_CHURN_HOST = "127.0.0.1"
$env:DECIVA_CHURN_PORT = "8010"
# $env:DECIVA_CHURN_DATA_DIR = "D:\deciva-data\churn"               # uploads, results and run list; one service process per folder
# $env:DECIVA_CHURN_MODEL_DIR = "D:\deciva-models\churn"
# $env:DECIVA_CHURN_MAX_UPLOAD_MB = "1024"
# $env:DECIVA_CHURN_MAX_ACTIVE_RUNS = "4"
# $env:DECIVA_CHURN_RETENTION_DAYS = "7"
# $env:DECIVA_CHURN_MAX_STALE_DAYS = "14"
# $env:DECIVA_CHURN_MEMORY_LIMIT = "4GB"
# $env:DECIVA_CHURN_THREADS = "4"
