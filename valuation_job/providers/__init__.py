"""Pick a data provider per stock. To add one: write a class like Edgar or Yahoo and list it in FUNDAMENTALS."""
import json
import os

from .base import Symbol
from .combined import Combined
from .edgar import Edgar
from .yahoo import Yahoo

FUNDAMENTALS = {"edgar": Edgar, "yahoo": Yahoo, "combined": Combined}
MARKET = {"yahoo": Yahoo}
OVERRIDES = {}  # ticker -> provider name, when the default is wrong for one stock


def symbol(ticker):
    home = os.environ.get("VJ_DIR") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(home, "watchlist.json")) as f:
        yahoo = next((s["yahoo"] for s in json.load(f)["stocks"] if s["ticker"] == ticker), ticker)
    return Symbol(ticker, yahoo=yahoo)


def _make(table, name):
    if name not in table:
        raise ValueError(f"unknown provider {name!r}; choose from {sorted(table)}")
    return table[name]()


def fundamentals_for(sym, name=None):
    return _make(FUNDAMENTALS, name or OVERRIDES.get(sym.ticker) or "combined")


def market_for(sym, name=None):
    return _make(MARKET, name or "yahoo")
