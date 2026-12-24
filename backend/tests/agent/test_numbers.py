import pytest

from app.agent.numbers import separate_citations, unsupported_numbers

OUTPUT = {
    "volatility": 0.12134,
    "var_95_inr": 268976.4,
    "total_value": "24993819.14",
    "effective_holdings": 8.76,
    "common_companies": 22,
    "as_of": "2026-12-22",
    "sharpe": -0.12,
    "reason": "Equity is 82.0% of the portfolio; the moderate limit is 70%",
    "name": "Nifty 50 ETF",
}


@pytest.mark.parametrize(
    "text",
    [
        "Volatility is 12.1% a year [1].",
        "Volatility is 12% a year.",
        "VaR is ₹2.69 lakh, or ₹2,68,976.",
        "The family has ₹2.50 crore, ₹2.5 Cr or Rs 24993819.14.",
        "It behaves like 8.8 equal holdings and shares 22 companies.",
        "As of 22 December 2026 the Sharpe ratio was -0.12.",
        "As of 2026-12-22, equity is 82% against a 70% limit.",
        "The Nifty 50 fund fell.",
        "1. Volatility is 12.1%\n2. Equity is 82%",
        "No numbers at all.",
    ],
)
def test_numbers_from_the_tools_are_accepted(text: str) -> None:
    assert unsupported_numbers(text, [OUTPUT]) == []


@pytest.mark.parametrize(
    ("text", "bad"),
    [
        ("Volatility is 13.1%.", ["13.1%"]),
        ("Volatility is 12.2%.", ["12.2%"]),
        ("The family has ₹2.6 crore.", ["₹2.6 crore"]),
        ("The family has ₹2.50 lakh.", ["₹2.50 lakh"]),
        ("It shares 22% of companies.", ["22%"]),  # a count is not a percentage
        ("Volatility is 12.1, up from 7.", ["12.1", "7"]),
        ("The return was 1,319%.", ["1,319%"]),
    ],
)
def test_anything_else_is_reported(text: str, bad: list[str]) -> None:
    assert unsupported_numbers(text, [OUTPUT]) == bad


def test_no_tool_output_supports_no_number() -> None:
    assert unsupported_numbers("About 5%.", []) == ["5%"]


def test_grouped_citations_are_separated() -> None:
    assert (
        separate_citations("Both hold [1, 2] and [3,4 and 5].") == "Both hold [1][2] and [3][4][5]."
    )
    assert separate_citations("One [1] and [2].") == "One [1] and [2]."
