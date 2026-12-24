"""The endpoints, with a scripted team and a real background thread."""

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent.review import router as review_router
from app.agent.router import get_model
from app.agent.tape import Tape
from app.config import Settings, get_settings
from app.main import app
from tests.agent.review.test_engine import COSTS, SWITCH, Team, _call, _plan, _review

BODY = {"goal": "Are we overpaying?", "profile": "moderate", "years": 10}
BASE = "/portfolios/demo/reviews"


@pytest.fixture
def client(api_settings: Settings) -> Iterator[TestClient]:
    team = Team(
        submit_plan=[_plan("costs", "switching")],
        propose_fund_switch=[*SWITCH],
        get_fund_costs=[*COSTS],
        submit_review=[_review()],
        submit_report=[_call("submit_report", text="You pay \u20b979,015 a year [1].")],
    )
    app.dependency_overrides[get_settings] = lambda: api_settings
    app.dependency_overrides[get_model] = lambda: team
    client = TestClient(app)
    client.post("/portfolios/demo/demo")
    yield client
    app.dependency_overrides.clear()


def _wait(client: TestClient) -> dict[str, Any]:
    for _ in range(300):
        view: dict[str, Any] = client.get(f"{BASE}/latest").json()
        if not view["active"]:
            return view
        time.sleep(0.1)
    raise AssertionError("The review did not stop")


def test_start_watch_and_approve_once(client: TestClient) -> None:
    assert client.get(f"{BASE}/latest").status_code == 404
    started = client.post(BASE, json=BODY).json()
    view = _wait(client)
    assert view["run"]["id"] == started["run"]["id"]
    assert view["run"]["status"] == "awaiting_approval"
    (proposal,) = view["run"]["proposals"]
    url = f"{BASE}/{view['run']['id']}/decision"
    assert client.post(url, json={"approve": [999]}).status_code == 422
    decided = client.post(url, json={"approve": [proposal["audit_id"]]}).json()["run"]
    assert decided["status"] == "finished"
    assert client.post(url, json={"approve": []}).status_code == 409
    entries = client.get("/portfolios/demo/audit").json()["data"]["entries"]
    assert [e["event"] for e in entries] == ["switch_proposed", "review_approved"]
    assert client.post(f"{BASE}/{view['run']['id']}/resume").status_code == 409


def test_a_recorded_review_needs_no_key_and_says_so(
    client: TestClient, api_settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(review_router, "PLAYBACK_PAUSE", 0)
    folder = tmp_path / "review"
    monkeypatch.setattr(type(api_settings), "review_dir", folder)
    assert client.post(f"{BASE}/recorded").status_code == 404
    recorder = Tape(app.dependency_overrides[get_model]())
    app.dependency_overrides[get_model] = lambda: recorder
    client.post(BASE, json=BODY)
    live = _wait(client)["run"]
    recorder.save(folder / "tape.json")
    (folder / "recording.json").write_text(
        json.dumps({"recorded_on": "2026-12-24", "request": BODY})
    )
    del app.dependency_overrides[get_model]  # no key is configured
    assert client.post(BASE, json=BODY).status_code == 503
    client.post(f"{BASE}/recorded")
    played = _wait(client)["run"]
    assert played["recorded_on"] == "2026-12-24"
    assert played["report"] == live["report"]
    assert played["status"] == "awaiting_approval"


def test_an_outdated_recording_pauses_with_a_reason(
    client: TestClient, api_settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "review"
    monkeypatch.setattr(type(api_settings), "review_dir", folder)
    Tape().save(folder / "tape.json")
    (folder / "recording.json").write_text(
        json.dumps({"recorded_on": "2026-12-24", "request": BODY})
    )
    client.post(f"{BASE}/recorded")
    run = _wait(client)["run"]
    assert run["status"] == "paused"
    assert "out of date" in run["paused_because"]


def test_only_the_demo_family(client: TestClient) -> None:
    text = b"owner,account,isin,name,units,price,as_of\nA,D1,INE009A01021,X,1,1,2026-12-22\n"
    client.post("/portfolios/mine/ingest", files={"broker_csv": text})
    assert client.post("/portfolios/mine/reviews", json=BODY).status_code == 403
