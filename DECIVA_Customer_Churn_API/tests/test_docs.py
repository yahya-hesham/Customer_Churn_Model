"""The documents must not drift away from the code."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = [p for p in ROOT.rglob("*.md") if ".venv" not in p.parts and "node_modules" not in p.parts]
read = lambda p: (ROOT / p).read_text(encoding="utf8")


def test_links_exist():
    broken = [f"{p.relative_to(ROOT)} -> {t}" for p in DOCS for t in re.findall(r"\]\((?!https?:|#)([^)#]+)", p.read_text(encoding="utf8")) if not (p.parent / t).exists()]
    assert not broken


def test_feature_specification_lists_the_model_inputs_in_order():
    rows = re.findall(r"^\| (\d+) \| `(\w+)`", read("docs/FEATURE_SPECIFICATION.md"), re.M)
    assert [int(n) for n, _ in rows] == list(range(1, 81))
    assert [f for _, f in rows] == json.loads(read("model/manifest.json"))["features"]


def test_every_code_is_documented():
    code = "".join(read(f"deciva_churn/{f}.py") for f in ("api", "ingest", "runs"))
    used = set(re.findall(r"(?:ChurnError|warn|_reject\(con,)\(?\s*\"([A-Z_]{4,})\"", code)) | {"INTERRUPTED", "INTERNAL_ERROR"}
    text = read("docs/DATA_CONTRACT.md") + read("docs/BACKEND_INTEGRATION.md") + read("openapi.json")
    assert len(used) > 35 and not {c for c in used if c not in text}


def test_kpi_guide_shows_the_checked_queries():
    guide, sql = read("database_design/CHURN_KPIS_FOR_BACKEND.md"), read("database_design/kpi_queries.sql")
    blocks = dict(re.findall(r"/\* (K\d\w?)\..*?\*/(.*?)(?=/\* K|\Z)", sql, re.S))
    assert len(blocks) == 8 and all(f"Query {k}:\n\n```sql\n{v.strip()}\n```" in guide for k, v in blocks.items())
    assert read("database_design/churn_erd.mmd").strip() in read("database_design/CHURN_DATABASE_DESIGN.md")


def test_examples_are_the_generated_ones():
    import sample_data as sd
    for name in ("transactions", "customers", "products"):
        assert (ROOT / f"examples/sample_{name}.csv").read_bytes() == sd.to_csv(getattr(sd, name)())
