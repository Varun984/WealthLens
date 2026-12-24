"""Check that every number in an answer came from a tool.

A number matches when some tool value, rounded to as many decimals as the answer shows, equals
it. Units have to agree: 12.1% matches a fraction of 0.121 and ₹2.5 crore matches 24,993,819.
"""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

type Json = dict[str, Json] | list[Json] | str | int | float | bool | None

_UNITS = {"%": "percent", "percent": "percent", "lakh": "lakh", "l": "lakh", "crore": "crore"}
_UNITS |= {"lakhs": "lakh", "cr": "crore", "crores": "crore"}
_SCALE = {"percent": Decimal("0.01"), "lakh": Decimal(10**5), "crore": Decimal(10**7)}
_NUMBER = re.compile(
    r"(?:₹|Rs\.? ?)?(?<![\w.])(?P<digits>\d[\d,]*(?:\.\d+)?)"
    r"(?:\s?(?P<unit>%|(?:percent|lakhs?|crores?|cr|l)\b))?",
    re.IGNORECASE,
)
_CITATION = re.compile(r"\[\d+\]")
_CITATION_GROUP = re.compile(r"\[(\d+(?:\s*(?:,|;|and)\s*\d+)+)\]")
_LIST_MARKER = re.compile(r"^\s*\d+[.)]\s", re.MULTILINE)
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


@dataclass(frozen=True)
class _Stated:
    text: str
    value: Decimal
    unit: str | None


def _stated(text: str) -> Iterator[_Stated]:
    # 2026-12-22 becomes 2026 12 22, so written-out and ISO dates compare alike.
    for match in _NUMBER.finditer(_ISO_DATE.sub(r"\1 \2 \3", text)):
        unit = match["unit"]
        yield _Stated(
            text=match[0].strip().rstrip(","),
            value=Decimal(match["digits"].replace(",", "")),
            unit=_UNITS[unit.lower()] if unit else None,
        )


def _known(output: Json) -> Iterator[tuple[Decimal, str | None]]:
    """Every value in a tool result, with the unit it was written with, if any."""
    if isinstance(output, dict):
        for value in output.values():
            yield from _known(value)
    elif isinstance(output, list):
        for value in output:
            yield from _known(value)
    elif isinstance(output, str):
        yield from ((n.value, n.unit) for n in _stated(output))
    elif isinstance(output, int | float) and not isinstance(output, bool):
        yield abs(Decimal(str(output))), None


def _matches(stated: _Stated, value: Decimal, unit: str | None) -> bool:
    if unit is None and stated.unit is not None:
        value = value / _SCALE[stated.unit]
    elif unit != stated.unit:
        return False
    exponent = stated.value.as_tuple().exponent
    assert isinstance(exponent, int)
    places = Decimal(1).scaleb(min(exponent, 0))
    return value.quantize(places, ROUND_HALF_UP) == stated.value


def separate_citations(text: str) -> str:
    """Write [1, 2] as [1][2], so a grouped citation is not taken for a figure."""
    return _CITATION_GROUP.sub(lambda m: "".join(f"[{n}]" for n in re.findall(r"\d+", m[1])), text)


def states_value(answer: str, value: float, tolerance: float = 0.02) -> bool:
    """Whether the answer gives this figure, in any unit, and not too coarsely rounded."""
    target = abs(Decimal(str(value)))
    return any(
        _matches(s, target, None)
        and abs(s.value * _SCALE.get(s.unit or "", Decimal(1)) - target)
        <= target * Decimal(tolerance)
        for s in _stated(_CITATION.sub("", answer))
    )


def unsupported_numbers(answer: str, outputs: Iterable[Json]) -> list[str]:
    """The numbers in ``answer`` that no tool output supports, as written."""
    known = {pair for output in outputs for pair in _known(output)}
    text = _LIST_MARKER.sub("", _CITATION.sub("", answer))
    return [s.text for s in _stated(text) if not any(_matches(s, v, u) for v, u in known)]
