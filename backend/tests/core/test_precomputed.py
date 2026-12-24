from pathlib import Path

from app.core.models import Frozen
from app.core.precomputed import precomputed


class Result(Frozen):
    value: float


def _never() -> Result:
    raise AssertionError("should have been read from the file")


def test_computes_every_time_without_a_folder() -> None:
    calls: list[int] = []

    def compute() -> Result:
        calls.append(1)
        return Result(value=0.1)

    assert precomputed(None, "x", Result, compute) == precomputed(None, "x", Result, compute)
    assert len(calls) == 2


def test_saves_once_then_reads(tmp_path: Path) -> None:
    folder = tmp_path / "results"
    first = precomputed(folder, "x", Result, lambda: Result(value=0.1 + 0.2))
    assert precomputed(folder, "x", Result, _never) == first
