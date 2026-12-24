"""Shared fixtures. Every test runs offline: any non-loopback connection fails."""

import socket
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.config import Settings, get_settings
from app.core.models import AssetClass, Holding, Portfolio
from app.core.store import PortfolioStore
from app.ingest.tool import ingest_files
from app.market.cache import MarketCache
from scripts.generate_demo import DEMO_PASSWORD

LOOPBACK = {"127.0.0.1", "::1", "localhost"}


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> None:  # noqa: ANN401
        # The Windows event loop talks to itself over loopback, so that stays allowed.
        if isinstance(address, tuple) and address[0] not in LOOPBACK:
            raise RuntimeError(f"Network access is blocked in tests: {address[0]}")
        real_connect(self, address)

    def no_dns(host: str | None, *args: Any, **kwargs: Any) -> list[Any]:  # noqa: ANN401
        raise RuntimeError(f"Network access is blocked in tests: {host}")

    monkeypatch.setattr(socket.socket, "connect", guarded)
    monkeypatch.setattr(socket, "getaddrinfo", no_dns)


@pytest.fixture
def settings() -> Settings:
    return get_settings()


@pytest.fixture
def cache(settings: Settings) -> MarketCache:
    return MarketCache(settings.cache_dir)


@pytest.fixture(scope="session")
def demo_portfolio(tmp_path_factory: pytest.TempPathFactory) -> Portfolio:
    """The demo family, parsed from its CAS and broker files."""
    settings = get_settings()
    return ingest_files(
        portfolio_id="demo",
        cache=MarketCache(settings.cache_dir),
        store=PortfolioStore(tmp_path_factory.mktemp("demo") / "demo.db"),
        cas_pdf=(settings.demo_dir / "sharma_cas.pdf").read_bytes(),
        cas_password=DEMO_PASSWORD,
        broker_csv=(settings.demo_dir / "sharma_broker.csv").read_bytes(),
    ).data


@pytest.fixture
def demo_dir(settings: Settings) -> Path:
    return settings.demo_dir


@pytest.fixture
def holding() -> Holding:
    return Holding(
        isin="INE009A01021",
        name="Infosys",
        asset_class=AssetClass.EQUITY,
        units=Decimal("10"),
        value=Decimal("11180.00"),
        owner="Rajesh Sharma",
        account="DEMO0001",
        as_of=date(2026, 12, 22),
    )


@pytest.fixture
def api_settings(settings: Settings, tmp_path: Path) -> Iterator[Settings]:
    """Real cache and demo files, but a throwaway database."""

    class TempSettings(Settings):
        @property
        def database_path(self) -> Path:
            return tmp_path / "test.db"

        @property
        def audit_path(self) -> Path:
            return tmp_path / "audit.db"

    # No key, so no test can call the real API by accident.
    yield TempSettings(data_dir=settings.data_dir, gemini_api_key=SecretStr(""))
