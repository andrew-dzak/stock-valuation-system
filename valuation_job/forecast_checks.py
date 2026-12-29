#!/usr/bin/env python3
"""Analyst forecasts (Yahoo, free, unofficial) next to our base case, for the daily email. Changes no model, value or alert.

Warns when 1. our base-case sales are more than GAP away from the analysts' average, or
2. the analysts' own average for one fiscal year moved a lot in about a month.

Saves the forecasts in forecasts/estimates.jsonl (one row per stock when something changed; old forecasts cannot be
fetched later, so never rewrite it) and what was already reported in forecasts/state.json, so that a warning is NEW
only once. Writes logs/forecast_checks_<TODAY>.json for compose_email.py.
"""
import datetime as dt
import importlib
import json
import os
import sys
import time
import urllib.parse

VJ = os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [VJ, os.path.join(VJ, "builders")]
from apply_results import _write_json, root, today  # noqa: E402
from providers.yahoo import crumb_session  # noqa: E402

GAP = 0.10         # our sales vs the analysts' average
GAP_CLEAR = 0.08   # a reported gap is forgotten below this, so one that hovers around 10% is not NEW every week
GAP_AGAIN = 0.10   # a reported gap is NEW again after it moved this much further
MOVE = {"sales": 0.05, "profit per share": 0.10}  # change of the analysts' average in about a month
MONTH = 30
MIN_ANALYSTS = 3
STORE = os.path.join(VJ, "forecasts", "estimates.jsonl")
STATE = os.path.join(VJ, "forecasts", "state.json")


def raw(d, *keys):
    for k in keys:
        d = d.get(k) if isinstance(d, dict) else None
    return d.get("raw") if isinstance(d, dict) else None


def parse(result):
    """The two fiscal-year rows of Yahoo's earningsTrend. Amounts in single units of `currency`."""
    out = []
    for p in ((result.get("earningsTrend") or {}).get("trend") or []):
        if p.get("period") in ("0y", "+1y") and p.get("endDate"):
            r, e = p.get("revenueEstimate") or {}, p.get("earningsEstimate") or {}
            out.append({"period": p["period"], "end": p["endDate"], "currency": r.get("revenueCurrency"),
                        "sales": raw(r, "avg"), "low": raw(r, "low"), "high": raw(r, "high"),
                        "n": raw(r, "numberOfAnalysts"), "year_ago": raw(r, "yearAgoRevenue"),
                        "eps": raw(e, "avg"), "eps_n": raw(e, "numberOfAnalysts"), "eps_currency": e.get("earningsCurrency"),
                        "eps_30d": raw(p, "epsTrend", "30daysAgo")})
    return sorted(out, key=lambda x: x["period"] != "0y")


def fetch(symbols):
    """{ticker: rows} and {ticker: error}. symbols = {ticker: Yahoo symbol}."""
    try:
        op, crumb = crumb_session()
    except Exception as e:
        return {}, dict.fromkeys(symbols, f"{type(e).__name__}: {e}")
    data, errors = {}, {}
    for t, sym in symbols.items():
        url = (f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{urllib.parse.quote(sym)}"
               f"?modules=earningsTrend&crumb={urllib.parse.quote(crumb)}")
        for last in (False, True):
            try:
                data[t] = parse(json.load(op.open(url, timeout=15))["quoteSummary"]["result"][0])
                break
            except Exception as e:
                if last:
                    errors[t] = f"{type(e).__name__}: {e}"
                else:
                    time.sleep(2)
        time.sleep(0.2)
    return data, errors


def spot(pair):
    from providers.yahoo import Yahoo
    return Yahoo().fx(pair, dt.date.fromisoformat(today())).rate


def model_sales(path):
    """Base-case sales in the workbook: [year before the base year, base year, first forecast year, ...]."""
    from openpyxl import load_workbook
    ws = load_workbook(path, data_only=True)["DCF"]
    seen = False
    for r in range(1, 220):
        a = str(ws.cell(r, 1).value or "").strip()
        seen = seen or a.startswith("INCOME STATEMENT")
        if seen and a == "Revenue":
            v = [ws.cell(r, c).value for c in range(4, 17)]
            while v and v[-1] is None:
                v.pop()
            return v
    raise ValueError("no Revenue row found in the workbook")


def load_model(stock):
    """{"base_end": last day of the base year, "sales": [...], "fx": rate typed in the model} or None (no config)."""
    t = stock["ticker"].lower()
    if not os.path.exists(os.path.join(VJ, "builders", f"cfg_{t}.py")):
        return None
    m = importlib.import_module(f"cfg_{t}")
    return {"base_end": dt.date(*map(int, m.CFG["base_fye"].split(","))),
            "sales": model_sales(os.path.join(root(), stock["model_file"])), "fx": getattr(m, "FX", None)}


def place(rows, sales, base_end):
    """Position of each row in the model's sales list, None if unsure. Both in the same currency and unit.

    Yahoo's year label can run one year ahead or behind around the year end, so it is checked against the sales of the
    year before: first the chain of the two rows, then the model's own figure for that year."""
    out = []

    def off(i, ago):
        prev = sales[i - 1] if 0 < i <= len(sales) else None
        return abs(ago / prev - 1) if prev and ago else None
    for k, r in enumerate(rows):
        label = 1 + round((dt.date.fromisoformat(r["end"]) - base_end).days / 365.25)
        ago = r["year_ago"]
        if k and out[0] is not None and ago and rows[0]["sales"] and abs(ago / rows[0]["sales"] - 1) < 0.01:
            out.append(out[0] + 1)
            continue
        o = off(label, ago)
        if o is None or o <= 0.05:
            out.append(label)
            continue
        near = [i for i in (label - 1, label + 1) if (d := off(i, ago)) is not None and d <= 0.03]
        out.append(near[0] if near else label if o <= 0.15 else None)
    return [i if i is not None and 1 <= i < len(sales) else None for i in out]


def year_end(base_end, i):
    try:
        return base_end.replace(year=base_end.year + i - 1).isoformat()
    except ValueError:  # 29 February
        return base_end.replace(year=base_end.year + i - 1, day=28).isoformat()


def same_year(a, b):
    return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days) < 60


def month_ago(history, ticker, year, day):
    """The saved row that applied about a month before `day`, else the oldest one saved. None on the first day."""
    old = [h for h in history if h["ticker"] == ticker and same_year(h["year_end"], year) and h["date"] < day]
    limit = (dt.date.fromisoformat(day) - dt.timedelta(days=MONTH)).isoformat()
    before = [h for h in old if h["date"] <= limit]
    return max(before, key=lambda h: h["date"]) if before else min(old, key=lambda h: h["date"], default=None)


def change(new, old):
    return None if new is None or not old else (new - old) / abs(old)


def amount(x):
    return f"{x / 1e9:,.2f}bn" if abs(x) >= 1e9 else f"{x / 1e6:,.0f}M"


def is_new(state, key, value, day, again):
    """Remember a reported warning. NEW on its first day, and again after it moved `again` further."""
    s = state.get(key)
    if s is None or abs(value - s["value"]) >= again:
        state[key] = {"value": round(value, 4), "date": day}
        return True
    return s["date"] == day


def check(stock, rows, model, history, state, day, rate, scale=1.0):
    """(warnings, history rows, note) for one stock."""
    t, warn, keep = stock["ticker"], [], []
    ours_all = [None if x is None else x * 1e6 * scale for x in model["sales"]]
    fxs = [1.0 if (r["currency"] or stock["currency"]) == stock["currency"] else rate(r["currency"], stock["currency"], model["fx"])
           for r in rows]
    pos = place([{**r, **{k: r[k] and r[k] * f for k in ("sales", "year_ago")}} for r, f in zip(rows, fxs)], ours_all, model["base_end"])
    if len(rows) == 2 and None not in pos and pos[1] - pos[0] == 2 and rows[1]["year_ago"]:
        # Just after annual results Yahoo's first row can keep the finished year's sales beside the next year's profit.
        # The year in between is the current one; its sales forecast is the second row's "year ago" figure.
        rows = [{**rows[0], "sales": rows[1]["year_ago"], **dict.fromkeys(("low", "high", "eps", "eps_n", "eps_30d"))}, rows[1]]
        pos = [pos[0] + 1, pos[1]]
    for r, i, fx in zip(rows, pos, fxs):
        if i is None:
            continue
        year = year_end(model["base_end"], i)
        name = f"year to {dt.date.fromisoformat(year):%b %Y}"
        keep.append({"date": day, "ticker": t, "year_end": year,
                     **{k: r[k] for k in ("currency", "sales", "low", "high", "n", "eps", "eps_n", "eps_currency")}})
        if r["sales"] and (r["n"] or 0) >= MIN_ANALYSTS:
            ours, theirs = ours_all[i], r["sales"] * fx
            gap, key = ours / theirs - 1, f"{t} {year} gap"
            if abs(gap) > GAP or (key in state and abs(gap) > GAP_CLEAR):
                warn.append({"ticker": t, "kind": "sales gap", "year_end": year, "gap": round(gap, 4), "new": is_new(state, key, gap, day, GAP_AGAIN),
                             "text": f"{name}: our base sales {amount(ours)} vs analysts {amount(theirs)} {stock['currency']} ({gap:+.0%}, {r['n']} analysts)"})
            else:
                state.pop(key, None)
        old = month_ago(history, t, year, day)
        moves = {"sales": (r["sales"], old and old["sales"], r["n"]),
                 # Yahoo's own 30-day-old figure works from the first day on; below 0.10 a percentage means nothing
                 "profit per share": (r["eps"], r["eps_30d"] if abs(r["eps_30d"] or 0) >= 0.10 else None, r["eps_n"])}
        for what, (now, then, n) in moves.items():
            c, key = change(now, then), f"{t} {year} {what}"
            if c is not None and abs(c) > MOVE[what] and (n or 0) >= MIN_ANALYSTS:
                show = amount if what == "sales" else (lambda x: f"{x:,.2f}")
                cur = r["currency"] if what == "sales" else r["eps_currency"]
                warn.append({"ticker": t, "kind": "forecast change", "year_end": year, "new": is_new(state, key, c, day, 2 * MOVE[what]),
                             "text": f"{name}: analysts' {what} forecast {'raised' if c > 0 else 'cut'} {c:+.0%} in about a month ({show(then)} to {show(now)} {cur})"})
            elif c is not None:
                state.pop(key, None)
    return warn, keep, "" if None not in pos else "a forecast year could not be matched to the model"


def unchanged(row, history):
    """True when the last saved row for this stock and year has the same figures."""
    old = [h for h in history if h["ticker"] == row["ticker"] and h["year_end"] == row["year_end"]]
    return bool(old) and {**old[-1], "date": ""} == {**row, "date": ""}


def run(stocks, history, state, day=None, get=fetch, load=load_model, fx=spot, scales=None):
    day, warn, new_rows, errors, models, rates = day or today(), [], [], [], {}, {}
    for s in stocks:
        try:
            if m := load(s):
                models[s["ticker"]] = (s, m)
        except Exception as e:
            errors.append(f"{s['ticker']}: model not readable: {type(e).__name__}: {e}")

    def rate(a, b, typed):
        if typed:  # the rate in the model, so that a currency move does not look like a sales gap
            return typed
        if a + b not in rates:
            rates[a + b] = fx(a + b)
        return rates[a + b]
    data, failed = get({t: s["yahoo"] for t, (s, _) in models.items()})
    if models and len(failed) == len(models):
        errors.append(f"all stocks: Yahoo gave no analyst forecasts ({next(iter(failed.values()))})")
    else:
        errors += [f"{t}: {e}" for t, e in failed.items()]
    for t, rows in data.items():
        s, m = models[t]
        try:
            if not rows:
                errors.append(f"{t}: Yahoo shows no analyst forecasts")
                continue
            w, keep, note = check(s, rows, m, history, state, day, rate, (scales or {}).get(t, 1.0))
        except Exception as e:
            errors.append(f"{t}: {type(e).__name__}: {e}")
            continue
        warn += w
        new_rows += [k for k in keep if not unchanged(k, history)]
        if note:
            errors.append(f"{t}: {note}")
    return {"date": day, "warnings": warn, "errors": errors, "checked": len(data)}, new_rows


def read_store():
    try:
        with open(STORE) as f:
            return [json.loads(line) for line in f if line.strip()]
    except FileNotFoundError:
        return []


def main():
    with open(os.path.join(VJ, "watchlist.json")) as f:
        stocks = json.load(f)["stocks"]
    with open(os.path.join(VJ, "model_checks.json")) as f:
        scales = {t: c["scale"] for t, c in json.load(f).items() if isinstance(c, dict) and c.get("scale")}
    try:
        with open(STATE) as f:
            state = json.load(f)
    except FileNotFoundError:
        state = {}
    out, rows = run(stocks, read_store(), state, scales=scales)
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    if rows:
        with open(STORE, "a") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)
    _write_json(STATE, state)
    _write_json(os.path.join(VJ, "logs", f"forecast_checks_{today()}.json"), out)
    print(f"forecast checks: {out['checked']} stocks, {len(rows)} rows saved, {len(out['warnings'])} warnings, {len(out['errors'])} errors")
    for w in out["warnings"]:
        print(f"- {'NEW ' if w['new'] else ''}{w['ticker']} {w['kind']}: {w['text']}")
    for e in out["errors"]:
        print(f"- not checked: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
