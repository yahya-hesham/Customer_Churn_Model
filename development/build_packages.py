"""Builds both ZIPs, then extracts them into clean folders outside the project, installs, and tests them there.
    python development/build_packages.py [--build-only]"""
import getpass, hashlib, http.client, json, os, re, shutil, subprocess, sys, tempfile, time, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; API = ROOT / "DECIVA_Customer_Churn_API"; OUT = ROOT / "deliverables"
SKIP = {"__pycache__", ".venv", "bin", "obj", "data", ".pytest_cache", "settings.ps1", ".env"}
manifest = json.loads((API / "model/manifest.json").read_text(encoding="utf8")); final = (API / "model" / manifest["file"]).is_file()
OUT.mkdir(exist_ok=True)
files = [p for p in sorted(API.rglob("*")) if p.is_file() and not SKIP & set(p.relative_to(API).parts)]
packages = {"DECIVA_Customer_Churn_API": [(p, p.relative_to(API).as_posix()) for p in files],
            "DECIVA_Customer_Churn_Database_Design": [(p, p.relative_to(API / "database_design").as_posix()) for p in files if "database_design" in p.relative_to(API).parts]}
STATUS = "DRAFT. The fitted model churn_model.joblib is missing, so this package cannot score real customers. See model/README.md.\n"

def scan(name, data):
    """Refuse private paths, customer hashes, keys and raw data."""
    if name.endswith((".pdf", ".joblib")): return []
    text = data.decode("utf8").replace(manifest.get("sha256") or "-", "")  # the hash of the model file is not a customer
    bad = [label for label, rx in {"private path": r"(?i)[a-z]:[\\/]+(users|computer_science)[\\/]|/home/\w|zzzzzz", "user name": "(?i)" + re.escape(getpass.getuser()), "H&M customer id": r"(?<!sha256\W{4})\b[0-9a-f]{64}\b",
           "private key": r"BEGIN [A-Z ]*PRIVATE KEY"}.items() if re.search(rx, text)]
    return [f"{name}: {b}" for b in bad]

problems = []
for package, entries in packages.items():
    with zipfile.ZipFile(OUT / f"{package}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for path, name in entries:
            data = path.read_bytes(); problems += scan(name, data)
            if name.endswith((".ipynb", ".parquet", ".duckdb", ".sqlite")) or (name.endswith(".csv") and not name.startswith("examples/sample_")): problems.append(f"{name}: not allowed")
            z.writestr(zipfile.ZipInfo.from_file(path, f"{package}/{name}"), data, zipfile.ZIP_DEFLATED)
        if not final and package.endswith("API"): z.writestr(f"{package}/DRAFT_STATUS.txt", STATUS)
    print(package, len(entries), "files", (OUT / f"{package}.zip").stat().st_size, "bytes")
if problems: sys.exit("REFUSED:\n" + "\n".join(problems))
if "--build-only" in sys.argv: sys.exit()

clean = Path(tempfile.mkdtemp(prefix="churn-clean-")); results = {"draft": not final}
env = {k: v for k, v in os.environ.items() if not k.startswith(("DECIVA_", "PYTHON", "VIRTUAL_ENV"))}
timings = {}
def run(cmd, cwd, **extra):
    start = time.time(); r = subprocess.run([str(c) for c in cmd], cwd=cwd, env={**env, **extra}, capture_output=True, text=True, encoding="utf8", errors="replace")
    timings[" ".join(Path(str(c)).name for c in cmd)[:60]] = round(time.time() - start)
    return r.returncode, r.stdout + r.stderr
try:
    for i, package in enumerate(packages):
        with zipfile.ZipFile(OUT / f"{package}.zip") as z: assert z.testzip() is None; z.extractall(clean / str(i))
    api, db = clean / "0/DECIVA_Customer_Churn_API", clean / "1/DECIVA_Customer_Churn_Database_Design"
    digest = lambda folder: {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}
    results["database design identical in both ZIPs"] = digest(api / "database_design") == digest(db) and "CHURN_KPIS_FOR_BACKEND.pdf" in digest(db)
    results["links work in the database ZIP"] = all((p.parent / t).exists() for p in db.rglob("*.md") for t in re.findall(r"\]\((?!https?:|#)([^)#]+)", p.read_text(encoding="utf8")))
    py = api / ".venv/Scripts/python.exe"
    def install():
        run(["py", "-3.13", "-m", "venv", ".venv"], api)
        return run([py, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", "requirements-test.txt"], api)
    with ThreadPoolExecutor(3) as pool:  # none of these needs the others
        jobs = [pool.submit(install), pool.submit(run, [sys.executable, ROOT / "development/evaluation/check_sql.py", db], ROOT), pool.submit(run, ["dotnet", "build", "dotnet/Deciva.CustomerChurn.sln"], api)]
        (code, log), (sql, _), (build, build_log) = (j.result() for j in jobs)
    assert code == 0, log[-2000:]; assert build == 0, build_log[-2000:]
    results["SQL and KPI examples"] = sql == 0
    results["pip check"] = run([py, "-m", "pip", "check"], api)[0] == 0
    key = "clean-install-key-0123"; run([py, "tests/fixture_model.py", clean / "fixture"], api)

    def serve(port, name, **extra):
        return subprocess.Popen([py, "run.py"], cwd=api, stderr=subprocess.DEVNULL, env={**env, "DECIVA_CHURN_API_KEYS": key, "DECIVA_CHURN_PORT": str(port), "DECIVA_CHURN_DATA_DIR": str(clean / name), **extra})
    def call(port, method, path, headers=(), body=None):
        for _ in range(120):
            try:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=60); c.request(method, path, body, dict(headers)); r = c.getresponse(); return r.status, r.read()
            except ConnectionRefusedError: time.sleep(0.5)
        raise RuntimeError("the service did not start")
    def stop(proc):
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    def as_delivered():
        proc = serve(8071, "data-delivered")
        try:
            status, body = call(8071, "GET", "/ready"); body = json.loads(body)
            return status == 200 if final else (status == 503 and body["problem"]["code"] == "MODEL_ARTIFACT_MISSING" and call(8071, "GET", "/health")[0] == 200)
        finally: stop(proc)
    def postman():
        """Replays the collection: same requests, headers, files and expected status."""
        c = json.loads((api / "postman/DECIVA_Customer_Churn.postman_collection.json").read_text(encoding="utf8")); v = {x["key"]: x["value"] for x in c["variable"]}; v["apiKey"] = key; ok = []
        proc = serve(8072, "data-postman", DECIVA_CHURN_MODEL_DIR=str(clean / "fixture"), DECIVA_CHURN_ALLOW_TEST_MODEL="1")
        fill = lambda s: re.sub(r"\{\{(\w+)\}\}", lambda m: v[m[1]], s)
        try:
            for item in c["item"]:
                q = item["request"]; headers = {h["key"]: fill(h["value"]) for h in q["header"]}; body = None
                if "body" in q:
                    parts = b""
                    for f in q["body"]["formdata"]:
                        name = f'form-data; name="{f["key"]}"' + ('; filename="x.csv"' if f["type"] == "file" else "")
                        parts += f"--b\r\nContent-Disposition: {name}\r\n\r\n".encode() + ((api / "postman" / f["src"]).read_bytes() if f["type"] == "file" else f["value"].encode()) + b"\r\n"
                    body = parts + b"--b--\r\n"; headers["Content-Type"] = "multipart/form-data; boundary=b"
                want = int(re.search(r"have\.status\((\d+)\)", item["event"][0]["script"]["exec"][0])[1])
                path = fill(q["url"]).replace(v["baseUrl"], ""); status, answer = call(8072, q["method"], path, headers, body); ok.append(status == want)
                if status == 202: v["runId"] = json.loads(answer)["run_id"]
                while item["name"] == "Run status" and json.loads(answer)["status"] in ("queued", "running"): time.sleep(0.3); answer = call(8072, "GET", path, headers)[1]
        finally: stop(proc)
        return f"{sum(ok)} of {len(ok)} requests as expected"
    def tests(real=False):
        return run([py, "-m", "pytest", "-q", "-n", "3", "-p", "no:cacheprovider"], api, **({"DECIVA_CHURN_TEST_REAL_MODEL": "1"} if real else {}))[1].strip().splitlines()[-1]
    def dotnet(*options):
        code, log = run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "run_dotnet_tests.ps1", *options], api)
        return dict(exit_code=code, passed=int((re.search(r"Passed: (\d+)", log) or [0, 0])[1]), sample="Activated" in log)
    def dotnet_all():  # one after the other: both use the same build folder
        return {"synthetic model": dotnet(), **({"real model": dotnet("-RealModel")} if final else {})}
    with ThreadPoolExecutor(4) as pool:  # independent processes, ports and data folders
        jobs = {"python tests": pool.submit(tests), **({"python tests, real model": pool.submit(tests, True)} if final else {}), "dotnet tests": pool.submit(dotnet_all), "service starts as delivered": pool.submit(as_delivered), "postman collection": pool.submit(postman)}
        results.update({k: f.result() for k, f in jobs.items()})
    results["seconds"] = timings
    results["sha256"] = {f"{p}.zip": hashlib.sha256((OUT / f"{p}.zip").read_bytes()).hexdigest() for p in packages}
finally:
    shutil.rmtree(clean, ignore_errors=True)
(ROOT / "development/reports/clean_install.json").write_text(json.dumps(results, indent=2)); print(json.dumps(results, indent=1))
