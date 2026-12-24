import pytest

from app.risk.overlap import fund_overlap


def test_overlap_by_hand() -> None:
    a = {"X": 0.5, "Y": 0.3, "Z": 0.2}
    b = {"X": 0.2, "Y": 0.4, "W": 0.4}
    [pair] = fund_overlap({"A": a, "B": b})
    assert pair.overlap == pytest.approx(0.2 + 0.3)
    assert pair.common_companies == 2
    assert [c.isin for c in pair.largest_common] == ["Y", "X"]


def test_identical_and_disjoint_funds() -> None:
    a = {"X": 0.6, "Y": 0.4}
    pairs = fund_overlap({"A": a, "B": a, "C": {"Z": 1.0}})
    assert {(p.fund_a, p.fund_b): p.overlap for p in pairs} == pytest.approx(
        {("A", "B"): 1.0, ("A", "C"): 0.0, ("B", "C"): 0.0}
    )
    assert pairs[0].overlap == max(p.overlap for p in pairs)


def test_one_fund_has_no_pairs() -> None:
    assert fund_overlap({"A": {"X": 1.0}}) == []
