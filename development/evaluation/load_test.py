"""Full-size run through a live HTTP service: time and peak memory. Uses the installed model; --fixture uses the synthetic one."""
import argparse, json, os, subprocess, sys, tempfile, time
from pathlib import Path
import gzip, http.client, psutil, shutil
ROOT = Path(__file__).resolve().parents[2]; API = ROOT / "DECIVA_Customer_Churn_API"
p = argparse.ArgumentParser(); p.add_argument("--transactions", type=Path, required=True); p.add_argument("--as-of", required=True); p.add_argument("--history-start", required=True); p.add_argument("--fixture", action="store_true"); a = p.parse_args()
sys.path.insert(0, str(API / "tests")); import fixture_model
KEY, PORT = "load-test-key-0123456789", 8061
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    if a.fixture: fixture_model.build(Path(tmp) / "model")
    env = {**os.environ, "DECIVA_CHURN_API_KEYS": KEY, "DECIVA_CHURN_PORT": str(PORT), "DECIVA_CHURN_DATA_DIR": f"{tmp}/data", "DECIVA_CHURN_MODEL_DIR": f"{tmp}/model" if a.fixture else str(API / "model"), "DECIVA_CHURN_ALLOW_TEST_MODEL": "1" if a.fixture else "0"}
    proc = subprocess.Popen([sys.executable, "run.py"], cwd=API, env=env, stderr=subprocess.DEVNULL)
    try:
        ps = psutil.Process(proc.pid); peak = 0
        def call(method, path, body=None, headers=None):
            c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=600)
            c.request(method, path, body, {"X-API-Key": KEY, "X-Organization-Id": "load", **(headers or {})}); r = c.getresponse(); return r.status, r.read()
        for _ in range(60):
            try: assert call("GET", "/ready")[0] == 200; break
            except Exception: time.sleep(0.5)
        b = "----x"; parts = []
        def field(n, v): return f'--{b}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode()
        packed = {}
        for n, f in (("transactions", a.transactions), ("customers", ROOT / "data/customers_cleaned.csv"), ("products", ROOT / "data/articles_cleaned.csv")):
            packed[n] = Path(tmp) / f"{n}.csv.gz"
            with f.open("rb") as i, gzip.open(packed[n], "wb", compresslevel=1) as o: shutil.copyfileobj(i, o, 1 << 20)
        def stream():
            yield field("as_of_date", a.as_of) + field("history_start", a.history_start)
            for n, f in packed.items():
                yield f'--{b}\r\nContent-Disposition: form-data; name="{n}"; filename="{n}.csv"\r\nContent-Type: text/csv\r\n\r\n'.encode()
                with f.open("rb") as h:
                    while x := h.read(1 << 20): yield x
                yield b"\r\n"
            yield f"--{b}--\r\n".encode()
        body = Path(tmp) / "body"; 
        with body.open("wb") as h:
            for x in stream(): h.write(x)
        t = time.perf_counter()
        with body.open("rb") as h: status, raw = call("POST", "/v1/churn/runs", h, {"Content-Type": f"multipart/form-data; boundary={b}", "Content-Length": str(body.stat().st_size)})
        up = time.perf_counter() - t; run = json.loads(raw); assert status == 202, run
        while True:
            kids = [ps, *ps.children(recursive=True)]; peak = max(peak, max(k.memory_info().peak_wset for k in kids))
            run = json.loads(call("GET", run["links"]["self"])[1])
            if run["status"] not in ("queued", "running"): break
            time.sleep(1)
        done = time.perf_counter() - t; assert run["status"] == "succeeded", run
        size = len(call("GET", run["links"]["predictions"])[1])
        r = dict(as_of=a.as_of, csv_mb=round(sum(f.stat().st_size for f in (a.transactions, ROOT / 'data/customers_cleaned.csv', ROOT / 'data/articles_cleaned.csv')) / 2**20), uploaded_gzip_mb=round(body.stat().st_size / 2**20), upload_seconds=round(up, 1), total_seconds=round(done, 1), peak_memory_mb=round(peak / 2**20), customers_scored=run["counts"]["customers_scored"], predictions_mb=round(size / 2**20), model=run["model"]["model_version"])
        (ROOT / "development/reports/load_test.json").write_text(json.dumps(r, indent=2)); print(json.dumps(r, indent=1))
    finally:
        for k in ps.children(recursive=True): k.kill()
        proc.kill(); proc.wait()
