"""Combine CAS and broker holdings into one row per owner and ISIN."""

import re
from collections.abc import Callable, Iterable

from app.core.models import Holding
from app.ingest.models import Parsed

type Key = tuple[str, ...]


def _owner_key(h: Holding) -> str:
    return " ".join(h.owner.casefold().split())


def _account_key(h: Holding) -> Key:
    return _owner_key(h), h.isin, re.sub(r"\s", "", h.account).casefold()


def _security_key(h: Holding) -> Key:
    return _owner_key(h), h.isin


def _add(a: Holding, b: Holding) -> Holding:
    accounts = dict.fromkeys(a.account.split("; ") + b.account.split("; "))
    return a.model_copy(
        update={
            "units": a.units + b.units,
            "value": a.value + b.value,
            "account": "; ".join(accounts),
            "as_of": min(a.as_of, b.as_of),
        }
    )


def _group(holdings: Iterable[Holding], key: Callable[[Holding], Key]) -> dict[Key, Holding]:
    grouped: dict[Key, Holding] = {}
    for h in holdings:
        k = key(h)
        grouped[k] = _add(grouped[k], h) if k in grouped else h
    return grouped


def merge_holdings(cas: list[Holding], broker: list[Holding]) -> Parsed:
    """The same security in the same account in both files is one holding, not two.

    When the two files disagree about it, the CAS wins because it comes from the registrar.
    """
    from_cas, from_broker = _group(cas, _account_key), _group(broker, _account_key)
    warnings: list[str] = []
    for key in from_cas.keys() & from_broker.keys():
        kept, dropped = from_cas[key], from_broker.pop(key)
        if kept.units == dropped.units:
            warnings.append(f"{kept.name} is in both files for the same account; counted once")
        else:
            warnings.append(
                f"{kept.name}: the files disagree on units (CAS {kept.units}, broker"
                f" {dropped.units}); used the CAS figure"
            )

    kept_rows = [*from_cas.values(), *from_broker.values()]
    if len({h.as_of for h in kept_rows}) > 1:
        warnings.append("Holdings are valued on different dates")
    merged = _group(kept_rows, _security_key).values()
    return Parsed(sorted(merged, key=lambda h: (h.owner, h.isin)), sorted(warnings))
