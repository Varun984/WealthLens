import pytest

from app.compliance.profile import QUESTIONS, Profile, assess
from app.compliance.rules import LIMITS, Exposure, check_suitability


def _answers(choice: int) -> dict[str, int]:
    return {q.id: choice for q in QUESTIONS}


@pytest.mark.parametrize(
    ("choice", "profile"),
    [(0, Profile.CONSERVATIVE), (1, Profile.MODERATE), (2, Profile.AGGRESSIVE)],
)
def test_consistent_answers_give_the_matching_profile(choice: int, profile: Profile) -> None:
    result = assess(_answers(choice))
    assert result.profile is profile
    assert result.score == len(QUESTIONS) * choice


def test_needing_the_money_soon_overrides_a_high_score() -> None:
    result = assess({**_answers(2), "horizon": 0})
    assert result.profile is Profile.CONSERVATIVE
    assert "three years" in result.reason


@pytest.mark.parametrize("bad", [{}, {**_answers(1), "extra": 1}, {**_answers(1), "horizon": 3}])
def test_incomplete_or_unknown_answers_are_rejected(bad: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="answer"):
        assess(bad)


def _exposure(equity: float, stock: float) -> Exposure:
    return Exposure(equity=equity, stocks={"Infosys": stock, "ITC": 0.01})


def test_limits_loosen_with_risk_appetite() -> None:
    order = [LIMITS[p] for p in (Profile.CONSERVATIVE, Profile.MODERATE, Profile.AGGRESSIVE)]
    assert order == sorted(order, key=lambda x: (x.equity, x.single_stock))


def test_exactly_at_the_limit_passes() -> None:
    limits = LIMITS[Profile.MODERATE]
    result = check_suitability(_exposure(limits.equity, limits.single_stock), Profile.MODERATE)
    assert result.suitable


def test_too_much_equity_is_blocked_with_the_numbers() -> None:
    result = check_suitability(_exposure(0.82, 0.03), Profile.CONSERVATIVE)
    assert not result.suitable
    failed = [r for r in result.rules if not r.passed]
    assert [r.rule for r in failed] == ["equity_cap"]
    assert failed[0].actual == 0.82
    assert "82.0%" in failed[0].reason


def test_each_stock_over_the_cap_is_named() -> None:
    result = check_suitability(_exposure(0.2, 0.2), Profile.AGGRESSIVE)
    failed = [r for r in result.rules if not r.passed]
    assert [r.rule for r in failed] == ["single_stock_cap"]
    assert "Infosys" in failed[0].reason


def test_no_direct_stocks_passes_the_stock_rule() -> None:
    assert check_suitability(Exposure(equity=0.1, stocks={}), Profile.CONSERVATIVE).suitable
