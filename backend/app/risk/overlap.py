"""How much two funds hold the same companies."""

from collections.abc import Mapping
from itertools import combinations

from app.core.models import Frozen


class CommonHolding(Frozen):
    isin: str
    weight_a: float
    weight_b: float


class FundPair(Frozen):
    fund_a: str
    fund_b: str
    overlap: float
    common_companies: int
    largest_common: list[CommonHolding]


def fund_overlap(funds: Mapping[str, Mapping[str, float]], top: int = 5) -> list[FundPair]:
    """Overlap is the sum of the smaller weight for each shared company: 0 is none, 1 identical."""
    pairs = []
    for (name_a, a), (name_b, b) in combinations(funds.items(), 2):
        shared = sorted(a.keys() & b.keys(), key=lambda i: (-min(a[i], b[i]), i))
        pairs.append(
            FundPair(
                fund_a=name_a,
                fund_b=name_b,
                overlap=sum(min(a[i], b[i]) for i in shared),
                common_companies=len(shared),
                largest_common=[
                    CommonHolding(isin=i, weight_a=a[i], weight_b=b[i]) for i in shared[:top]
                ],
            )
        )
    return sorted(pairs, key=lambda p: -p.overlap)
