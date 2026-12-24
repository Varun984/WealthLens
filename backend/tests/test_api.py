from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app
from scripts.generate_demo import DEMO_PASSWORD


@pytest.fixture
def client(api_settings: Settings) -> Iterator[TestClient]:
    app.dependency_overrides[get_settings] = lambda: api_settings
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_upload_then_read_back(client: TestClient, demo_dir: Path) -> None:
    created = client.post(
        "/portfolios/demo/ingest",
        files={
            "cas_pdf": (demo_dir / "sharma_cas.pdf").read_bytes(),
            "broker_csv": (demo_dir / "sharma_broker.csv").read_bytes(),
        },
        data={"cas_password": DEMO_PASSWORD},
    )
    assert created.status_code == 200, created.text
    assert created.json()["sources"]
    assert client.get("/portfolios/demo").json()["data"] == created.json()["data"]


def test_bad_csv_lists_the_problems(client: TestClient) -> None:
    text = b"owner,account,isin,name,units,price,as_of\nA,D1,BAD,X,1,1,2026-12-22\n"
    response = client.post("/portfolios/demo/ingest", files={"broker_csv": text})
    assert response.status_code == 422
    assert response.json()["details"][0].startswith("line 2:")


def test_no_files(client: TestClient) -> None:
    assert client.post("/portfolios/demo/ingest").status_code == 422


def test_upload_size_limit(client: TestClient, api_settings: Settings) -> None:
    api_settings.max_upload_bytes = 10
    response = client.post("/portfolios/demo/ingest", files={"broker_csv": b"x" * 11})
    assert response.status_code == 413


def test_unknown_portfolio(client: TestClient) -> None:
    assert client.get("/portfolios/none").status_code == 404


def test_risk_and_signals_match_the_agent_tools(client: TestClient, demo_dir: Path) -> None:
    broker = (demo_dir / "sharma_broker.csv").read_bytes()
    client.post("/portfolios/demo/ingest", files={"broker_csv": broker})
    paths = ["risk/allocation", "risk/market", "risk/overlap"]
    for path in [*(f"/portfolios/demo/{p}" for p in paths), "/signals"]:
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.json()["sources"], path


def test_risk_of_an_unknown_security_explains_why(client: TestClient) -> None:
    text = b"owner,account,isin,name,units,price,as_of\nA,D1,US0378331005,Apple,1,1,2026-12-22\n"
    client.post("/portfolios/x/ingest", files={"broker_csv": text})
    response = client.get("/portfolios/x/risk/market")
    assert response.status_code == 422
    assert "US0378331005" in response.json()["message"]
