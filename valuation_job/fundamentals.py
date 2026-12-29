#!/usr/bin/env python3
"""Reported annual results (up to 4 years, Yahoo) for the quality grade. Writes fundamentals.json.

  fundamentals.py          refresh entries older than MAX_AGE days (a daily pipeline step)
  fundamentals.py --all    refresh everything

A failed or thin fetch keeps the old entry and exits 1, so the pipeline reports it. Amounts are in the company's
reporting currency; the grade only uses ratios, so no conversion is needed.
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

VJ = os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(VJ, "fundamentals.json")
MAX_AGE = 14
FIELDS = {"rev": "OperatingRevenue", "op": "OperatingIncome", "ebitda": "NormalizedEBITDA", "fcf": "FreeCashFlow",
          "sbc": "StockBasedCompensation", "interest": "InterestExpense", "debt": "TotalDebt",
          "cash": "CashCashEquivalentsAndShortTermInvestments", "ic": "InvestedCapital", "tax": "TaxRateForCalcs",
          "shares": "OrdinarySharesNumber"}
NEEDED = ("rev", "op", "fcf")


def parse(result):
    """Yahoo timeseries result -> list of years, oldest first, keeping only years with revenue, profit and FCF."""
    names, by = {"annual" + v: k for k, v in FIELDS.items()}, {}
    for x in result:
        k = x["meta"]["type"][0]
        for p in x.get(k) or []:
            if p and k in names:
                by.setdefault(p["asOfDate"], {"end": p["asOfDate"]})[names[k]] = p["reportedValue"]["raw"]
    return [by[d] for d in sorted(by) if all(n in by[d] for n in NEEDED)]


def fetch(sym):
    url = (f"https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{sym}?type="
           + ",".join("annual" + v for v in FIELDS.values()) + f"&period1=1483228800&period2={int(time.time())}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    years = parse(json.load(urllib.request.urlopen(req, timeout=30))["timeseries"]["result"] or [])
    if len(years) < 3:
        raise ValueError(f"only {len(years)} complete years")
    return years


def main(argv):
    today = os.environ.get("VAL_TODAY", dt.date.today().isoformat())
    stocks = json.load(open(os.path.join(VJ, "watchlist.json")))["stocks"]
    data = json.load(open(PATH)) if os.path.exists(PATH) else {}
    old = lambda t: t not in data or (dt.date.fromisoformat(today) - dt.date.fromisoformat(data[t]["fetched"])).days > MAX_AGE
    todo = [s for s in stocks if os.path.exists(os.path.join(VJ, "builders", f"cfg_{s['ticker'].lower()}.py"))
            and ("--all" in argv or old(s["ticker"]))]
    bad = []

    def one(s):
        try:
            return s["ticker"], fetch(s["yahoo"]), None
        except Exception as e:
            return s["ticker"], None, f"{type(e).__name__}: {e}"
    with ThreadPoolExecutor(4) as ex:
        for t, years, err in ex.map(one, todo):
            if err:
                bad.append(f"{t} ({err})")
            else:
                data[t] = {"fetched": today, "source": "Yahoo fundamentals (annual, as reported)", "years": years}
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
        f.write("\n")
    os.replace(tmp, PATH)
    print(f"fundamentals: {len(todo) - len(bad)} refreshed, {len(bad)} failed" + (": " + "; ".join(bad) if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
