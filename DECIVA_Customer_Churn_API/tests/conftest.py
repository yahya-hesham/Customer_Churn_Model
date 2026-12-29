import io
import os
import sys
import time
from datetime import date
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).resolve().parents[1])]
import fixture_model  # noqa: E402
import sample_data as sd  # noqa: E402
from deciva_churn.app import create_app  # noqa: E402
from deciva_churn.config import Settings  # noqa: E402
from deciva_churn.model import ChurnModel  # noqa: E402
from deciva_churn.scoring import score_exports  # noqa: E402

KEY = "unit-test-key-0123456789"
REAL_MODEL = os.environ.get("DECIVA_CHURN_TEST_REAL_MODEL") == "1"  # run the same tests with the approved model in model/


@pytest.fixture(scope="session")
def fixture_dir(tmp_path_factory):
    return fixture_model.build(tmp_path_factory.mktemp("model"))


@pytest.fixture(scope="session")
def model_dir(request):
    return Path(__file__).resolve().parents[1] / "model" if REAL_MODEL else request.getfixturevalue("fixture_dir")


@pytest.fixture(scope="session")
def model(model_dir):
    return ChurnModel.load(model_dir, allow_test_model=not REAL_MODEL)


@pytest.fixture
def settings(tmp_path, model_dir):
    return Settings(api_keys=(KEY, "second-key-9876543210"), data_dir=tmp_path / "data", model_dir=model_dir, allow_test_model=not REAL_MODEL, threads=2, memory_limit="1GB")


@pytest.fixture
def app(settings):
    app = create_app(settings)
    yield app
    app.extensions["deciva_churn"].stop()


class Api:
    def __init__(self, client, org="org-a", key=KEY):
        self.client, self.headers = client, {"X-API-Key": key, "X-Organization-Id": org}

    def submit(self, as_of="2020-09-22", start="2020-03-27", key=None, drop=(), **files):
        data = {"as_of_date": as_of, "history_start": start}
        for name, default in (("transactions", sd.transactions), ("customers", sd.customers), ("products", sd.products)):
            if name not in drop:
                data[name] = (io.BytesIO(files.get(name) or sd.to_csv(default())), name + ".csv")
        return self.client.post("/v1/churn/runs", data=data, headers={**self.headers, **({"Idempotency-Key": key} if key else {})})

    def get(self, path):
        return self.client.get(path, headers=self.headers)

    def wait(self, response):
        assert response.status_code == 202, response.json
        for _ in range(600):
            run = self.get(response.json["links"]["self"]).json
            if run["status"] not in ("queued", "running"):
                return run
            time.sleep(0.05)
        raise AssertionError("run did not finish")


@pytest.fixture
def api(app):
    return Api(app.test_client())


@pytest.fixture
def score(tmp_path, settings, model):
    """score(transactions=..., as_of=...) without Flask -> (summary, {customer_id: row})"""
    import csv
    counter = iter(range(1000))

    def run(transactions=None, customers=None, products=None, as_of=sd.AS_OF, start=sd.START):
        work = tmp_path / f"w{next(counter)}"
        work.mkdir()
        files = {}
        for name, rows in (("transactions", transactions or sd.transactions()), ("customers", customers or sd.customers()), ("products", products or sd.products())):
            files[name] = work / f"{name}.csv"
            files[name].write_bytes(rows if isinstance(rows, bytes) else sd.to_csv(rows))
        out = work / "out"
        summary = score_exports(files, as_of, start, model, settings, work, out, "org-a", "run-1")
        return summary, {r["customer_id"]: r for r in csv.DictReader((out / "predictions.csv").open(encoding="utf8"))}
    return run
