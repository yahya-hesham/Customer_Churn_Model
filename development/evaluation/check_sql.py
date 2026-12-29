"""Checks the reference SQL without a SQL Server: parses every T-SQL statement, then runs the KPI, export and outcome
queries on the fictional data in DuckDB (translated by sqlglot) and compares with hand-calculated answers.
This proves the formulas and the syntax sqlglot knows. It does not replace a run on SQL Server."""
import json, re, sys
from datetime import date
from pathlib import Path
import duckdb, sqlglot
from sqlglot import exp
ROOT = Path(__file__).resolve().parents[2]
D = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "DECIVA_Customer_Churn_API/database_design"
read = lambda n: (D / n).read_text(encoding="utf8")
strip = lambda s: re.sub(r"--[^\n]*", "", re.sub(r"/\*.*?\*/", "", s, flags=re.S))

parsed = {}
for name in ("reference_schema.sql", "example_queries.sql", "kpi_queries.sql", "kpi_example_data.sql"):
    text = strip(read(name)).replace("\nGO", "\n;")
    # THROW and the persisted computed column are outside sqlglot's grammar; both are standard T-SQL
    text = re.sub(r"IF @@ROWCOUNT[^;]*;", "", text).replace("PERSISTED NOT NULL", "PERSISTED")
    parsed[name] = [s for s in sqlglot.parse(text, read="tsql", error_level=sqlglot.ErrorLevel.RAISE) if s]
tables = {}
con = duckdb.connect()
con.execute("CREATE SCHEMA dbo")
for s in parsed["reference_schema.sql"]:
    if isinstance(s, exp.Create) and s.kind == "TABLE":
        cols = {c.name: (c.args.get("kind").sql("duckdb") if c.args.get("kind") else "DATE") for c in s.this.expressions if isinstance(c, exp.ColumnDef)}
        name = s.this.this.name; tables[name] = cols
        kinds = {k: ("DECIMAL(19,10)" if "DECIMAL(19" in v else "DECIMAL(9,8)" if "DECIMAL(9" in v else "DATE" if v == "DATE" else "BIGINT" if "INT" in v or v in ("BOOLEAN", "BIT") else "VARCHAR") for k, v in cols.items()}
        con.execute(f"CREATE TABLE dbo.{name} (" + ", ".join(f'"{k}" DATE GENERATED ALWAYS AS (AsOfDate + CAST(HorizonDays AS INTEGER))' if k == "OutcomeEndDate" else f'"{k}" {v}' for k, v in kinds.items()) + ")")
fk = [(s.this.this.name, r) for s in parsed["reference_schema.sql"] if isinstance(s, exp.Create) and s.kind == "TABLE" for r in re.findall(r"REFERENCES dbo\.(\w+)", s.sql("tsql"))]
assert all(r in tables for _, r in fk), "foreign key to a missing table"
for s in parsed["kpi_example_data.sql"]:
    if isinstance(s, exp.Insert):
        con.execute(s.sql("duckdb"))

sections = dict(re.findall(r"/\* (K\d\w?)\..*?\*/(.*?)(?=/\* K|\Z)", read("kpi_queries.sql"), re.S))
examples = {int(n): q for n, q in re.findall(r"/\* -+ (\d)\..*?\*/(.*?)(?=/\* -+ \d|\Z)", read("example_queries.sql"), re.S)}


def run(sql, **params):
    for k, v in params.items():
        sql = re.sub(rf"@{k}\b", f"CAST('{v}' AS DATE)" if isinstance(v, date) else repr(v), sql)
    assert "@" not in strip(sql), "unbound parameter"
    r = con.execute(sqlglot.transpile(strip(sql).strip().rstrip(";"), read="tsql", write="duckdb")[0])
    return [dict(zip([c[0] for c in r.description], row)) for row in r.fetchall()] if r.description else []


results, bad = {}, []
def check(label, got, **want):
    results[label] = {k: (float(got[k]) if got[k] is not None and not isinstance(got[k], (str, date)) else str(got[k]) if got[k] is not None else None) for k in want}
    for k, v in want.items():
        ok = got[k] is None if v is None else abs(float(got[k]) - v) < 5e-7 if isinstance(v, (int, float)) else got[k] == v
        if not ok: bad.append(f"{label}.{k}: got {got[k]}, expected {v}")

run(examples[8], OrganizationId=1)  # outcomes are produced by the shipped query, not typed in
outcomes = dict(con.execute("SELECT CustomerId, Outcome FROM dbo.ChurnOutcomes").fetchall())
if outcomes != {1: "Churned", 2: "Churned", 3: "Retained", 4: "Retained", 5: "Churned", 6: "Retained", 7: "Retained", 9: "Unknown"}: bad.append(f"outcomes: {outcomes}")
run(examples[8], OrganizationId=1)
if con.execute("SELECT COUNT(*) FROM dbo.ChurnOutcomes").fetchone()[0] != 8: bad.append("outcome query is not repeatable")
check("K0", run(sections["K0"], OrganizationId=1)[0], ChurnRunId=3); check("K0 other organization", run(sections["K0"], OrganizationId=2)[0], ChurnRunId=5)
now, common = dict(OrganizationId=1, ChurnRunId=3), dict(PriorityCutoff=0.5)
check("K0b", run(sections["K0b"], **now)[0], ChurnRunId=1)
check("K1", run(sections["K1"], **now, **common)[0], CustomersKnown=10, CustomersEligible=8, CustomersScored=8, ScoringCoverage=1.0, EligibleShare=.8, PriorityCustomers=4, PriorityShare=.5, MeanRisk=.45625, ExpectedChurners=3.65)
if run(sections["K1"], OrganizationId=2, ChurnRunId=3, **common): bad.append("K1 shows another organization's run")
bands = {r["Band"]: (r["Customers"], float(r["Share"])) for r in run(sections["K2"], **now)}
results["K2"] = {str(k): v for k, v in bands.items()}
if bands != {1: (2, .25), 2: (1, .125), 3: (2, .25), 4: (1, .125), 5: (2, .25)}: bad.append(f"K2: {bands}")
check("K3", run(sections["K3"], **now, **common, PreviousRunId=1)[0], MatchedCustomers=7, MeanRiskNow=3.6 / 7, MeanRiskBefore=3.2 / 7, MeanRiskChange=.4 / 7, NewlyPriority=1, NoLongerPriority=0)
seg = {r["Segment"]: r for r in run(sections["K4"], **now, **common)}
check("K4 ACTIVE", seg["ACTIVE"], Customers=5, PriorityCustomers=2, MeanRisk=.41); check("K4 PRE-CREATE", seg["PRE-CREATE"], Customers=3, PriorityCustomers=2, MeanRisk=1.6 / 3)
check("K5", run(sections["K5"], **now)[0], Customers=8, TotalSpend=920, SpendAtRisk=435, SpendAtRiskShare=435 / 920)
june = dict(OrganizationId=1, ChurnRunId=1)
check("K6 cutoff 0.50", run(sections["K6"], **june, Cutoff=.5)[0], ScoredCustomers=8, KnownOutcomes=7, OutcomeCoverage=7 / 8, ActualChurnRate=3 / 7, Precision_=2 / 3, Recall_=2 / 3, FalsePositiveRate=1 / 4, CalibrationGap=.2 / 7)
check("K6 model threshold", run(sections["K6"], **june, Cutoff=.16495996)[0], Precision_=3 / 7, Recall_=1.0, FalsePositiveRate=1.0)
check("K6 not matured", run(sections["K6"], **now, Cutoff=.5)[0], KnownOutcomes=0, ActualChurnRate=None, Precision_=None, Recall_=None, FalsePositiveRate=None, CalibrationGap=None)
dates = run(examples[1], OrganizationId=1)[0]
if str(dates["HistoryStart"])[:10] != "2020-04-02": bad.append(f"history start {dates}")
rows = run(examples[2], OrganizationId=1, HistoryStart=date(2020, 4, 2), AsOfDate=date(2020, 9, 28))
if len(rows) != 10 or {r["customer_id"] for r in rows} != {f"000{i}" for i in range(1, 9)}: bad.append(f"export rows {len(rows)}")
if len(run(examples[3], OrganizationId=1)) != 9 or len(run(examples[4], OrganizationId=1)) != 2: bad.append("customer or product export")
state = {c: run(examples[7], OrganizationId=1, ChurnRunId=3, CustomerId=c)[0]["ScoringState"] for c in (1, 10)}
if state != {1: "Scored", 10: "NOT_IN_RUN"}: bad.append(str(state))
report = {"statements_parsed": {k: len(v) for k, v in parsed.items()}, "tables": len(tables), "foreign_keys": len(fk), "kpi_results": results, "problems": bad}
if len(sys.argv) == 1: (ROOT / "development/reports/sql_check.json").write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=1)); sys.exit(bool(bad))
