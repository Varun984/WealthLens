from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agent.router import get_model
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


def _load_demo(client: TestClient, demo_dir: Path) -> None:
    client.post(
        "/portfolios/demo/ingest",
        files={
            "cas_pdf": (demo_dir / "sharma_cas.pdf").read_bytes(),
            "broker_csv": (demo_dir / "sharma_broker.csv").read_bytes(),
        },
        data={"cas_password": DEMO_PASSWORD},
    )


def test_upload_to_order_list(client: TestClient, demo_dir: Path) -> None:
    """The week 3 gate, without the chat."""
    _load_demo(client, demo_dir)
    questions = client.get("/questionnaire").json()["questions"]
    profile = client.post("/risk-profile", json={q["id"]: 2 for q in questions}).json()["profile"]
    assert client.get("/portfolios/demo/optimise").status_code == 200
    ok = client.post(
        "/portfolios/demo/rebalance", json={"method": "mean_variance", "profile": profile}
    )
    assert ok.json()["data"]["plan"]["orders"]
    blocked = client.post(
        "/portfolios/demo/rebalance", json={"method": "mean_variance", "profile": "conservative"}
    )
    assert blocked.json()["data"]["plan"] is None
    trail = client.get("/portfolios/demo/audit").json()["data"]
    assert [e["event"] for e in trail["entries"]] == ["rebalance_proposed", "rebalance_blocked"]
    assert trail["intact"]


def test_incomplete_questionnaire(client: TestClient) -> None:
    assert client.post("/risk-profile", json={"horizon": 1}).status_code == 422


def test_chat_without_a_key_says_so(client: TestClient, demo_dir: Path) -> None:
    _load_demo(client, demo_dir)
    response = client.post("/portfolios/demo/chat", json={"question": "Hi"})
    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["message"]


def test_chat_refuses_anything_but_the_demo_files(client: TestClient, demo_dir: Path) -> None:
    app.dependency_overrides[get_model] = lambda: None  # would fail if the chat got that far
    changed = (demo_dir / "sharma_broker.csv").read_bytes() + b"\n"
    client.post("/portfolios/mine/ingest", files={"broker_csv": changed})
    response = client.post("/portfolios/mine/chat", json={"question": "Hi"})
    assert response.status_code == 403
    assert "demo family" in response.json()["message"]


def test_demo_loads_without_files(client: TestClient) -> None:
    loaded = client.post("/portfolios/demo/demo")
    assert loaded.status_code == 200
    assert len(loaded.json()["data"]["holdings"]) == 15


def test_uploads_can_be_turned_off(
    client: TestClient, api_settings: Settings, demo_dir: Path
) -> None:
    closed = api_settings.model_copy(update={"uploads_enabled": False})
    app.dependency_overrides[get_settings] = lambda: closed
    broker = (demo_dir / "sharma_broker.csv").read_bytes()
    refused = client.post("/portfolios/demo/ingest", files={"broker_csv": broker})
    assert refused.status_code == 403
    assert client.post("/portfolios/demo/demo").status_code == 200


def test_costs_and_a_fund_switch(client: TestClient) -> None:
    assert client.post("/portfolios/demo/demo").status_code == 200
    costs = client.get("/portfolios/demo/costs").json()
    assert costs["tool"] == "costs.audit"
    assert costs["sources"]
    body = {"profile": "moderate", "years": 10}
    switch = client.post("/portfolios/demo/fund-switch", json=body).json()
    assert switch["data"]["plan"]["best"] == "switch_selected"
    entries = client.get("/portfolios/demo/audit").json()["data"]["entries"]
    assert entries[-1]["event"] == "switch_proposed"
    too_long = {"profile": "moderate", "years": 99}
    assert client.post("/portfolios/demo/fund-switch", json=too_long).status_code == 422


def test_the_evaluation_is_optional(
    client: TestClient, api_settings: Settings, tmp_path: Path
) -> None:
    api_settings.data_dir = tmp_path
    assert client.get("/evaluation").status_code == 404
