"""Shared types and definitions for data providers."""
import datetime as dt
import http.client
import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Literal, Protocol

SUMS = ("revenue", "cost", "gross", "op", "da", "sbc", "interest", "tax", "ocf", "capex")  # added up over a period
LEVELS = ("cash", "st_investments", "debt", "minority")  # balance on the period-end date
AVERAGES = ("diluted_shares",)  # cannot be added or subtracted
FIELDS = SUMS + LEVELS + AVERAGES
PARTS = {"ebitda": ("op", "da"), "fcf": ("ocf", "capex"), "net_debt": ("debt", "cash", "st_investments")}
Period = Literal["annual", "quarterly"]


class NotCovered(Exception):
    """The provider has no usable data for this request."""


@dataclass(frozen=True)
class Symbol:
    ticker: str
    yahoo: str = ""
    edgar: bool = True  # False: never look this one up at the SEC

    def __post_init__(self):
        if not self.yahoo:
            object.__setattr__(self, "yahoo", self.ticker)

    @property
    def sec_filer(self):
        """Tickers with an exchange suffix are foreign listings; the same letters can be another US company."""
        return self.edgar and "." not in self.yahoo


@dataclass
class Statement:
    """One period, in whole currency units. A field the source does not give is None, never 0."""
    end: str
    period: str
    currency: str
    source: str
    values: dict
    filed: str | None = None
    raw: dict = field(default_factory=dict)  # field -> the source's own field name(s)
    notes: list = field(default_factory=list)
    conflicts: dict = field(default_factory=dict)  # field -> (used, the other figure); None = not given

    def __post_init__(self):
        bad = set(self.values) - set(FIELDS)
        if bad:
            raise ValueError(f"unknown fields: {sorted(bad)}")

    def __getattr__(self, name):
        if name in FIELDS:
            return self.values.get(name)
        raise AttributeError(name)

    def doubtful(self, figure):
        """True if this figure, or something it is calculated from, should be looked up in the filing first."""
        return any(k in self.conflicts for k in PARTS.get(figure, (figure,)))

    @property
    def ebitda(self):
        return None if None in (self.op, self.da) else self.op + self.da

    @property
    def fcf(self):
        return None if None in (self.ocf, self.capex) else self.ocf - self.capex

    @property
    def net_debt(self):
        """Borrowings - cash - short-term investments; negative = net cash. Leases and restricted cash left out."""
        return None if None in (self.debt, self.cash) else self.debt - self.cash - (self.st_investments or 0)


@dataclass(frozen=True)
class ShareCount:
    basic: float
    date: str
    source: str


@dataclass(frozen=True)
class Price:
    date: str
    close: float
    currency: str


@dataclass(frozen=True)
class Rate:
    pair: str
    rate: float
    date: str
    source: str


class FundamentalsProvider(Protocol):
    name: str

    def statements(self, sym: Symbol, period: Period, limit: int) -> list[Statement]: ...  # oldest first

    def shares(self, sym: Symbol) -> ShareCount: ...


class MarketProvider(Protocol):
    name: str

    def closes(self, sym: Symbol, start: dt.date) -> list[Price]: ...

    def fx(self, pair: str, on: dt.date) -> Rate: ...


def days(a, b):
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def ttm(quarters):
    """Last four quarters as one Statement, or None if they are not four in a row in one currency."""
    q = sorted(quarters, key=lambda s: s.end)[-4:]
    if len(q) < 4 or len({s.currency for s in q}) > 1 or any(not 80 <= days(a.end, b.end) <= 105 for a, b in zip(q, q[1:])):
        return None
    last = q[-1]
    v = {k: None if any(s.values.get(k) is None for s in q) else sum(s.values[k] for s in q) for k in SUMS}
    v.update({k: last.values.get(k) for k in LEVELS})
    conflicts = {k: c for s in q for k, c in s.conflicts.items() if k in SUMS or (k in LEVELS and s is last)}
    return Statement(end=last.end, period="ttm", currency=last.currency, source=last.source, values=v,
                     filed=last.filed, raw=last.raw, notes=list(last.notes), conflicts=conflicts)


def missing_notes(values):
    names = {"revenue": "revenue", "ocf": "operating cash flow", "capex": "capex", "cash": "cash", "diluted_shares": "diluted shares"}
    return [f"no {label} given" for k, label in names.items() if values.get(k) is None]


def fresh_shares(value, date, source, today=None, max_age=400):
    today = today or dt.date.today()
    if (today - dt.date.fromisoformat(date)).days > max_age:
        raise NotCovered(f"{source}: newest share count is from {date}")
    return ShareCount(value, date, source)


def get_json(url, user_agent):
    req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept-Encoding": "identity"})
    for last_try in (False, True):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError:
            raise  # refused or not found: asking again does not help
        except (OSError, http.client.HTTPException):
            if last_try:
                raise
