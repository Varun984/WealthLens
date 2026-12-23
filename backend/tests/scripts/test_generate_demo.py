from pathlib import Path

from app.market.cache import MarketCache
from scripts.generate_demo import build_family, write_files


def test_same_seed_gives_the_same_family(cache: MarketCache) -> None:
    assert build_family(cache) == build_family(cache)


def test_committed_files_are_up_to_date(cache: MarketCache, demo_dir: Path, tmp_path: Path) -> None:
    write_files(build_family(cache), tmp_path)
    for name in ("sharma_broker.csv", "expected_holdings.csv"):
        assert (tmp_path / name).read_bytes() == (demo_dir / name).read_bytes()
