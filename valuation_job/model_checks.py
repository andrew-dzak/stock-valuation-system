#!/usr/bin/env python3
"""Warnings about model inputs, for the daily email. Changes no model, value or alert.

1. Temporary cash lines (estimated Q4 cash flow, recent buybacks...) that a newer balance sheet already contains.
2. Balance sheet and revenue figures that differ from the SEC / Yahoo figures (providers/, free).

Settings: model_checks.json. Writes logs/model_checks_<TODAY>.json = {"warnings": [{ticker, kind, text, new}], ...};
"new" = not in the previous run's file, so only a new warning triggers an email on an otherwise quiet day.
"""
import datetime as dt
import glob
import importlib
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

VJ = os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [VJ, os.path.join(VJ, "builders")]
from apply_results import _write_json, today  # noqa: E402
import providers  # noqa: E402
from providers.base import days, ttm  # noqa: E402

TOL = {"cash": 0.02, "debt": 0.02, "revenue": 0.02}  # of the reported figure
LATE_DAYS = 75  # accounts should be out this long after a period ends
TEMP = re.compile(r"^est\.|fcf|free cash flow|cash (burn|use)|dividend|buyback|repurchase|\brepayment|proceeds|severance|"
                  r"acquisition|purchase price|mark-to-market", re.I)
CASH = re.compile(r"cash|short-term (inv|dep)|marketable|current interest-bearing|^investments \(", re.I)
NOT_CASH = re.compile(r"^restricted|^(?!cash).*(equity|non-current|long-term|non-marketable)", re.I)
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def label_date(label):
    """'(9/30/26)' or '(30 Sep 2026)' in a bridge label -> ISO date, else None."""
    if m := re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{2})\b", label):
        return dt.date(2000 + int(m[3]), int(m[1]), int(m[2])).isoformat()
    if m := re.search(r"\b(\d{1,2}) ([A-Z][a-z]{2})[a-z]* (\d{4})\b", label):
        return dt.date(int(m[3]), MONTHS[m[2].lower()], int(m[1])).isoformat()
    return None


def permanent(bridge, conf):
    """Bridge lines without the temporary ones."""
    return [b for b in bridge if b[0] not in conf.get("lines", {}) and (b[0] in conf.get("not_temporary", []) or not TEMP.search(b[0]))]


def balance_date(bridge, conf):
    """(date, problem). The oldest date on the cash lines, else on any lasting line, else the date typed in the
    settings, which only counts while the figure it was typed for is still in the model."""
    keep = permanent(bridge, conf)
    for lines in ([b for b in keep if CASH.search(b[0])], keep):
        found = [d for d in (label_date(b[0]) for b in lines) if d]
        if found:
            return min(found), ""
    u = conf.get("undated")
    if not u:
        return None, "no balance sheet date in the model or in model_checks.json"
    now = {b[0]: b[1] for b in keep}.get(u["line"])
    if now is None or abs(now - u["value"]) > 0.001 * abs(u["value"]):
        return None, f"\"{u['line']}\" changed since its date was noted; put the balance sheet date in its label"
    return u["date"], ""


def check_lines(bridge, conf, day, newest=None):
    """Double-count warnings for one stock. newest = date of the newest published balance sheet, None if unknown."""
    out, lines = [], conf.get("lines", {})
    here = {b[0]: b[1] for b in bridge}
    for lab in here:
        if TEMP.search(lab) and lab not in lines and lab not in conf.get("not_temporary", []):
            out.append(("unlisted", f"\"{lab}\" looks temporary but is not listed in model_checks.json"))
    active = {k: v for k, v in lines.items() if k in here}
    if not active:
        return out
    bal, why = balance_date(bridge, conf)
    if bal is None:
        return out + [("balance date", why)]
    for lab, w in active.items():
        amount = f"\"{lab}\" ({here[lab]:,.0f}M)" if not conf.get("scale") else f"\"{lab}\" ({here[lab]:,.0f} bn)"
        if bal >= w["to"]:
            out.append(("double count", f"{amount} is already in the {bal} balance sheet now used: remove it"))
        elif bal > w["from"]:
            out.append(("double count", f"{amount} is partly in the {bal} balance sheet now used: keep only the part after that date"))
        elif w["kind"] == "bridge":  # covers the gap to the year end: a newer balance sheet should replace it
            if newest and days(w["from"], newest) > 20:
                out.append(("newer accounts", f"accounts to {newest} are out; load them, then remove or shorten {amount}"))
            elif days(w["to"], day) > LATE_DAYS and not (newest and newest > w["from"]):
                out.append(("newer accounts", f"accounts to {w['to']} should be out by now; load them, then remove {amount}"))
    return out


def model_figures(cfg, conf, fx=1.0):
    """Cash and debt as typed in the model, in millions of the reporting currency."""
    k = conf.get("scale", 1) / fx
    keep = permanent(cfg["bridge"], conf)
    debt = [v for _, v, _, d in keep if d]
    return {"cash": k * sum(v for lab, v, _, d in keep if not d and v > 0 and CASH.search(lab) and not NOT_CASH.search(lab)),
            "debt": k * sum(debt),
            "revenue": k * cfg["target_ltm"]["rev"] if cfg.get("target_ltm", {}).get("rev") else None}


def check_figures(cfg, conf, quarters, fx=1.0):
    """(warnings, what could not be checked) for one stock."""
    bal, _ = balance_date(cfg["bridge"], conf)
    s = next((q for q in quarters if bal and abs(days(q.end, bal)) <= 20), None)
    if s is None:
        return [], ["cash", "debt", "revenue"]
    mine, out, skipped = model_figures(cfg, conf, fx), [], []
    year = ttm([q for q in quarters if q.end <= s.end])
    theirs = {"cash": None if s.cash is None else s.cash + (s.st_investments or 0), "debt": s.debt,
              "revenue": year.revenue if year and not cfg.get("skip_ltm") else None}
    for k, tol in TOL.items():
        a, b = mine[k], theirs[k]
        if a is None or b is None:
            skipped.append(k)
            continue
        b /= 1e6
        known = conf.get("accepted", {}).get(k, {})
        if abs(a - b - known.get("gap", 0)) > tol * max(abs(b), 1):
            more = f" (a difference of {known['gap']:,.0f} is expected: {known['why']})" if known else ""
            out.append((k, f"{'last-12-month revenue' if k == 'revenue' else k} at {s.end}: model {a:,.1f}, reported {b:,.1f} {s.currency} million{more}"))
    return out, skipped


def load_model(t):
    """(CFG, FX rate typed in the model, if any) or None for a stock without a config."""
    if not os.path.exists(os.path.join(VJ, "builders", f"cfg_{t.lower()}.py")):
        return None
    m = importlib.import_module(f"cfg_{t.lower()}")
    return m.CFG, getattr(m, "FX", None)


def fetch(tickers):
    src = providers.FUNDAMENTALS["combined"]()

    def one(t):
        try:
            return src.statements(providers.symbol(t), "quarterly", 5), ""
        except Exception as e:  # one dead lookup must not stop the others
            return [], f"{t}: {type(e).__name__}: {e}"
    with ThreadPoolExecutor(4) as ex:
        return dict(zip(tickers, ex.map(one, tickers)))


def previous(day):
    """Warning texts of the last run before today."""
    old = [f for f in sorted(glob.glob(os.path.join(VJ, "logs", "model_checks_*.json"))) if os.path.basename(f)[13:23] < day]
    try:
        with open(old[-1]) as f:
            return {(w["ticker"], w["text"]) for w in json.load(f)["warnings"]}
    except (IndexError, ValueError, KeyError):
        return set()


def run(tickers, conf, get=fetch, load=load_model, day=None, seen=()):
    day = day or today()
    warn, skipped, errors, models = [], {}, [], {}
    for t in tickers:
        try:
            m = load(t)
            if m:
                models[t] = m
        except Exception as e:
            errors.append(f"{t}: model not readable: {type(e).__name__}: {e}")
    data = get(list(models))
    for t, (cfg, fx) in models.items():
        c, (quarters, err) = conf.get(t, {}), data[t]
        if err:
            errors.append(err)
        newest = quarters[-1].end if quarters else None
        try:
            figs, miss = check_figures(cfg, c, quarters, fx if c.get("converted") else 1.0)
            for kind, text in check_lines(cfg["bridge"], c, day, newest) + figs:
                warn.append({"ticker": t, "kind": kind, "text": text, "new": (t, text) not in seen})
        except Exception as e:
            errors.append(f"{t}: {type(e).__name__}: {e}")
            continue
        if miss:
            skipped[t] = miss
    return {"date": day, "warnings": warn, "not_checked": skipped, "errors": errors}


def main():
    with open(os.path.join(VJ, "watchlist.json")) as f:
        tickers = [s["ticker"] for s in json.load(f)["stocks"]]
    with open(os.path.join(VJ, "model_checks.json")) as f:
        conf = json.load(f)
    out = run(tickers, conf, seen=previous(today()))
    _write_json(os.path.join(VJ, "logs", f"model_checks_{today()}.json"), out)
    print(f"model checks: {len(out['warnings'])} warnings, {len(out['errors'])} errors")
    for w in out["warnings"]:
        print(f"- {w['ticker']} {w['kind']}: {w['text']}")
    for e in out["errors"]:
        print(f"- not checked: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
