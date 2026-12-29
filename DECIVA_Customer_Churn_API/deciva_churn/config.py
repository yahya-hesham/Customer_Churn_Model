"""Settings. Every value comes from an environment variable named DECIVA_CHURN_<NAME>."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
PREFIX = "DECIVA_CHURN_"


@dataclass(frozen=True)
class Settings:
    api_keys: tuple[str, ...]
    host: str = "127.0.0.1"
    port: int = 8010
    data_dir: Path = PACKAGE_ROOT / "data"
    model_dir: Path = PACKAGE_ROOT / "model"
    max_upload_mb: int = 1024          # whole request, as sent
    max_unpacked_mb: int = 8192        # per file, after gunzip
    max_active_runs: int = 4           # queued + running, all organizations
    retention_days: int = 7            # result files
    metadata_days: int = 90            # run status rows
    max_stale_days: int = 14           # newest sale may be at most this old at the as-of date
    memory_limit: str = "4GB"          # DuckDB; it spills to disk above this
    threads: int = 4
    batch_rows: int = 100_000
    allow_test_model: bool = False     # tests only: accept the synthetic fixture model

    def __post_init__(self):
        if not self.api_keys or any(len(k) < 16 for k in self.api_keys):
            raise ValueError(f"Set {PREFIX}API_KEYS to one or more comma-separated keys of at least 16 characters.")

    @classmethod
    def from_env(cls, env=os.environ) -> "Settings":
        values: dict = {"api_keys": tuple(k.strip() for k in env.get(PREFIX + "API_KEYS", "").split(",") if k.strip())}
        for name, field in cls.__dataclass_fields__.items():
            raw = env.get(PREFIX + name.upper())
            if name == "api_keys" or raw in (None, ""):
                continue
            if field.type == "int":
                values[name] = int(raw)
            elif field.type == "Path":
                values[name] = Path(raw).resolve()
            elif field.type == "bool":
                values[name] = raw.lower() in ("1", "true", "yes")
            else:
                values[name] = raw
        return cls(**values)
