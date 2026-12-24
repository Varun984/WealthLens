"""Run the slow backtests once while the deployment image is built.

WEALTHLENS_RESULTS_DIR says where the results go. See deploy/Dockerfile.
"""

from app.config import get_settings
from app.market.cache import MarketCache
from app.optimise.tool import comparison_for
from app.signals.router import signals


def main() -> None:
    settings = get_settings()
    if settings.results_dir is None:
        raise SystemExit("Set WEALTHLENS_RESULTS_DIR first")
    signals(settings)
    comparison_for(MarketCache(settings.cache_dir), settings.policies_path)
    print("Saved", ", ".join(sorted(p.name for p in settings.results_dir.iterdir())))


if __name__ == "__main__":
    main()
