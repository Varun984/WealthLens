"""Load uploaded files into the store, and read a stored portfolio back for the agent."""

import hashlib

from app.core.models import Portfolio, Source, ToolResult
from app.core.store import PortfolioStore
from app.ingest.broker import parse_broker_csv
from app.ingest.cas import parse_cas_pdf
from app.ingest.merge import merge_holdings
from app.ingest.models import IngestError, Parsed
from app.market.cache import MarketCache

TOOL = "ingest.portfolio"


def _upload_source(id_: str, content: bytes, parsed: Parsed) -> Source:
    # File names can contain personal details, so an upload is identified by its hash.
    digest = hashlib.sha256(content).hexdigest()[:12]
    return Source(
        id=id_, ref=f"upload sha256:{digest}", as_of=min(h.as_of for h in parsed.holdings)
    )


def ingest_files(
    *,
    portfolio_id: str,
    cache: MarketCache,
    store: PortfolioStore,
    cas_pdf: bytes | None = None,
    cas_password: str = "",
    broker_csv: bytes | None = None,
) -> ToolResult[Portfolio]:
    """Parse the files, merge them, save the portfolio and return it. Uploads are not kept."""
    if cas_pdf is None and broker_csv is None:
        raise IngestError("Upload a CAS PDF, a broker CSV, or both")
    known = cache.instruments()
    sources: list[Source] = []
    cas = broker = Parsed([])
    if cas_pdf is not None:
        cas = parse_cas_pdf(cas_pdf, cas_password, known)
        sources.append(_upload_source("cas_pdf", cas_pdf, cas))
    if broker_csv is not None:
        broker = parse_broker_csv(broker_csv, known)
        sources.append(_upload_source("broker_csv", broker_csv, broker))
    merged = merge_holdings(cas.holdings, broker.holdings)
    portfolio = Portfolio(
        id=portfolio_id,
        holdings=merged.holdings,
        lots=cas.lots,
        sources=[*sources, cache.source("instruments")],
        warnings=[*cas.warnings, *broker.warnings, *merged.warnings],
    )
    store.save(portfolio)
    return get_portfolio(portfolio_id, store=store)


def get_portfolio(portfolio_id: str, *, store: PortfolioStore) -> ToolResult[Portfolio]:
    """Agent tool: the family's current holdings, total value and valuation date."""
    portfolio = store.load(portfolio_id)
    return ToolResult[Portfolio](
        tool=TOOL, data=portfolio, sources=portfolio.sources, warnings=portfolio.warnings
    )
