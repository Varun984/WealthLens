"""What can wake the watcher. These rules are plain code: they notice, and the agent judges."""

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from app.agent.limits import exposure
from app.agent.watch.asof import AsOfCache, Ledger
from app.compliance.profile import Profile
from app.compliance.rules import check_suitability
from app.core.models import Frozen, Lot
from app.costs.tax import EXEMPTION, held_beyond, tax_year

type Kind = Literal["instalment", "holding_period", "tax_year", "exit_load", "limit", "market_fall"]
INDEX = "NIFTYBEES.NS"
FALLS = (0.05, 0.10, 0.15)
YEAR = 252  # trading days
REMIND = timedelta(days=30)


class WatchEvent(Frozen):
    kind: Kind
    text: str


@dataclass
class Memory:
    """What the rules have already reported, so one situation wakes the watcher once."""

    limits: dict[str, bool] = field(default_factory=dict)
    deepest_fall: float = 0.0
    seen: set[str] = field(default_factory=set)


def _instalments(ledger: Ledger, fresh: list[Lot], cache: AsOfCache) -> list[WatchEvent]:
    plans, known = cache.fund_plans(), cache.instruments()
    into = [x for x in fresh if x.isin in plans and x.isin not in ledger.redirected]
    return [
        WatchEvent(
            kind="instalment",
            text=f"A monthly instalment of {x.cost:,.0f} rupees went into"
            f" {known[x.isin].name}, a plan that pays commission.",
        )
        for x in into
    ]


def _holding_periods(ledger: Ledger, day: date, cache: AsOfCache) -> list[WatchEvent]:
    """Equity units in regular plans that became long-term since yesterday."""
    plans, known = cache.fund_plans(), cache.instruments()
    yesterday = day - timedelta(days=1)
    turned: dict[str, float] = {}
    for x in ledger.lots:
        if x.isin not in plans or known[x.isin].asset_class != "equity":
            continue
        if held_beyond(x.bought, day, 12) and not held_beyond(x.bought, yesterday, 12):
            turned[x.isin] = turned.get(x.isin, 0.0) + float(x.cost)
    return [
        WatchEvent(
            kind="holding_period",
            text=f"Units of {known[i].name} that cost {cost:,.0f} rupees have now been held for"
            " more than 12 months, so a gain on them is taxed at the lower long-term rate.",
        )
        for i, cost in turned.items()
    ]


def _tax_year(ledger: Ledger, day: date, cache: AsOfCache, memory: Memory) -> list[WatchEvent]:
    found = []
    still = any(x.isin in cache.fund_plans() for x in ledger.lots)
    holds = "The family still holds" if still else "The family no longer holds"
    start, end = f"start {tax_year(day)}", f"end {tax_year(day)}"
    if (day.month, day.day) >= (4, 1) and day.month == 4 and start not in memory.seen:
        memory.seen.add(start)
        found.append(
            f"A new tax year has begun, with a fresh {EXEMPTION:,.0f} rupee exemption for"
            f" long-term equity gains. {holds} units in regular plans."
        )
    if date(tax_year(day) + 1, 4, 1) - day <= REMIND and end not in memory.seen:
        memory.seen.add(end)
        used = sum(max(g.equity_long, 0.0) for g in ledger.taken_in(tax_year(day)).values())
        found.append(
            f"The tax year ends within 30 days. Long-term equity gains of {used:,.0f} rupees have"
            f" been taken against the {EXEMPTION:,.0f} rupee exemption. {holds} units in regular"
            " plans."
        )
    return [WatchEvent(kind="tax_year", text=t) for t in found]


def _exit_loads(ledger: Ledger, day: date, cache: AsOfCache, memory: Memory) -> list[WatchEvent]:
    found = []
    held = {x.isin for x in ledger.lots}
    for plan in cache.fund_plans().values():
        rule = plan.loads[-1]
        key = f"load {plan.regular} {rule.start}"
        if key in memory.seen:
            continue
        memory.seen.add(key)
        if (day - rule.start).days > 7:
            continue  # an old rule, not news
        name = cache.instruments()[plan.regular].name.removesuffix(" (Regular)")
        in_regular, in_direct = plan.regular in held, plan.direct in held
        where = "regular" if in_regular else "direct" if in_direct else "no"
        found.append(
            WatchEvent(
                kind="exit_load",
                text=f"{name} changed its exit load for units bought from {rule.start}: now"
                f" {rule.rate:.0%} for {rule.months} months. The family holds its {where} plan."
                if where != "no"
                else f"{name} changed its exit load. The family does not hold this fund.",
            )
        )
    return found


def _limits(
    ledger: Ledger, day: date, cache: AsOfCache, profile: Profile, memory: Memory
) -> list[WatchEvent]:
    """Only a change counts: inside to outside, or back."""
    result = check_suitability(exposure(ledger.portfolio(day, cache), cache), profile)
    found = []
    for rule in result.rules:
        if memory.limits.get(rule.rule, True) != rule.passed:
            text = f"{'Back inside' if rule.passed else 'Outside'} a suitability limit."
            found.append(WatchEvent(kind="limit", text=f"{text} {rule.reason}."))
        memory.limits[rule.rule] = rule.passed
    return found


def _market(cache: AsOfCache, memory: Memory) -> list[WatchEvent]:
    closes = cache.prices([INDEX])[INDEX].dropna().iloc[-YEAR:]
    fall = 1 - float(closes.iloc[-1] / closes.max())
    if fall < FALLS[0] / 2:
        memory.deepest_fall = 0.0  # recovered, so the next fall is news again
    crossed = max((f for f in FALLS if fall >= f), default=0.0)
    if crossed <= memory.deepest_fall:
        return []
    memory.deepest_fall = crossed
    return [
        WatchEvent(
            kind="market_fall",
            text=f"The Nifty 50 is {fall:.1%} below its highest close of the past year.",
        )
    ]


def notice(
    ledger: Ledger, day: date, cache: AsOfCache, profile: Profile, memory: Memory, fresh: list[Lot]
) -> list[WatchEvent]:
    """``fresh`` holds the purchases since the last trading day."""
    return [
        *_instalments(ledger, fresh, cache),
        *_holding_periods(ledger, day, cache),
        *_tax_year(ledger, day, cache, memory),
        *_exit_loads(ledger, day, cache, memory),
        *_limits(ledger, day, cache, profile, memory),
        *_market(cache, memory),
    ]
