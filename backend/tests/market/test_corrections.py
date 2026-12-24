import pandas as pd
import pytest

from app.market.clean import Correction, apply_corrections


def frame(close: list[float]) -> pd.DataFrame:
    days = pd.bdate_range("2026-01-01", periods=len(close))
    return pd.DataFrame({"date": days, "symbol": "X", "close": close, "adj_close": close})


BONUS = Correction("X", pd.Timestamp("2026-01-05"), "missed bonus", ratio=1 / 1.5)
DEMERGER = Correction("X", pd.Timestamp("2026-01-05"), "demerger", ratio=None)


def test_missed_bonus_rescales_everything_before_it() -> None:
    fixed = apply_corrections(frame([150, 153, 102, 103]), [BONUS])
    assert fixed["close"].tolist() == pytest.approx([100, 102, 102, 103])
    assert fixed["adj_close"].tolist() == pytest.approx([100, 102, 102, 103])


def test_demerger_gives_a_flat_day_in_returns_but_keeps_the_traded_price() -> None:
    fixed = apply_corrections(frame([150, 200, 120, 126]), [DEMERGER])
    assert fixed["close"].tolist() == [150, 200, 120, 126]
    assert fixed["adj_close"].tolist() == pytest.approx([90, 120, 120, 126])


def test_correction_is_skipped_once_the_feed_is_right() -> None:
    clean = frame([100, 102, 102, 103])
    pd.testing.assert_frame_equal(apply_corrections(clean, [BONUS, DEMERGER]), clean)


def test_other_symbols_are_untouched() -> None:
    other = frame([150, 200, 120, 126]).assign(symbol="Y")
    pd.testing.assert_frame_equal(apply_corrections(other, [DEMERGER]), other)
