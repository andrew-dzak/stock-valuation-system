#!/usr/bin/env python3
"""Check the free data sources against figures typed from annual reports, and against each other.

  python3 compare_providers.py                 every company in providers/reference.json
  python3 compare_providers.py AAA BBB         only these
  python3 compare_providers.py --watchlist     no filing check: what the combined source knows per watchlist stock
  python3 compare_providers.py --out FILE.md   also save the report

Reads the internet, changes nothing. Not part of the daily job.
"""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor

import providers
from providers.base import PARTS, days, ttm

METRICS = {"revenue": 0.005, "fcf": 0.02, "net_debt": 0.02, "diluted_shares": 0.005}  # allowed difference


def reference():
    with open(os.path.join(os.path.dirname(os.path.abspath(providers.__file__)), "reference.json")) as f:
        return {k: v for k, v in json.load(f).items() if not k.startswith("_")}


def expected(y):
    return {"revenue": y["revenue"], "fcf": y["ocf"] - y["capex"],
            "net_debt": y["debt"] - y["cash"] - y["st_investments"], "diluted_shares": y["diluted_shares"]}


def mark(metric, got, want):
    if got is None or want is None:
        return "missing"
    return "ok" if abs(got - want) <= METRICS[metric] * abs(want) else "MISS"


def near(statements, end):
    """The statement for this period: sources differ by a few days (Yahoo uses month ends)."""
    return next((s for s in statements if abs(days(s.end, end)) <= 20), None)


def value(s, metric):
    v = getattr(s, metric) if s else None
    return None if v is None else v / 1e6


def explain(s, metric, result):
    """Why a figure is absent, or which source fields a wrong one was built from."""
    if s is None:
        return "period not available"
    if result == "missing":
        return "; ".join(s.notes)
    return f"wrong {metric}, built from " + ", ".join(s.raw.get(k, f"no {k}") for k in PARTS.get(metric, (metric,))) if result == "MISS" else ""


def fetch(ref, provs, period, limit):
    """{(ticker, provider): statements}; a failure becomes an empty list plus an error line."""
    jobs, errors = [(t, p) for t in ref for p in provs], []

    def one(job):
        t, p = job
        try:
            return p.statements(providers.symbol(t), period, limit), None
        except Exception as e:  # one dead source must not hide the others
            return [], f"{p.name} {t} {period}: {type(e).__name__}: {e}"
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, jobs))
    errors = [e for _, e in res if e]
    return {(t, p.name): s for (t, p), (s, _) in zip(jobs, res)}, errors


def run_annual(ref, provs):
    data, errors = fetch(ref, provs, "annual", 4)
    rows = []
    for t, r in ref.items():
        for y in r["years"]:
            want = expected(y)
            for p in provs:
                s = near(data[t, p.name], y["end"])
                if s and s.currency != r["currency"]:
                    errors.append(f"{p.name} {t} {y['end']}: currency {s.currency}, report uses {r['currency']}")
                    s = None
                for m in METRICS:
                    got = value(s, m)
                    rows.append({"ticker": t, "end": y["end"], "metric": m, "provider": p.name,
                                 "flagged": bool(s and s.doubtful(m)), "want": want[m], "got": got,
                                 "mark": mark(m, got, want[m]),
                                 "note": explain(s, m, mark(m, got, want[m]))})
    return rows, errors


def run_latest_quarter(ref, provs):
    """No filing figure here: only shows whether the sources agree with each other."""
    data, errors = fetch(ref, provs, "quarterly", 6)
    rows = []
    for t in ref:
        ends = [data[t, p.name][-1].end for p in provs if data[t, p.name]]
        both = [s.end for s in data[t, provs[0].name] if all(near(data[t, p.name], s.end) for p in provs)]
        end = max(both) if both else max(ends, default=None)
        newest = {p.name: data[t, p.name][-1].end if data[t, p.name] else "none" for p in provs}
        for m in METRICS:
            got = {p.name: value(near(data[t, p.name], end), m) if end else None for p in provs}
            vals = list(got.values())
            rows.append({"ticker": t, "end": end, "metric": m, "got": got, "newest": newest,
                         "mark": "one source only" if None in vals else mark(m, vals[1], vals[0])})
    return rows, errors


def num(v):
    return "-" if v is None else f"{v:,.1f}"


def report(annual, quarter, errors, names):
    out = ["# Data provider check", "", "Millions. Net debt below zero = net cash.", "", "## Against the annual reports", "",
           "| Company | Year end | Figure | Report | " + " | ".join(names) + " |", "|---" * (4 + len(names)) + "|"]
    cells = {}
    for r in annual:
        cells.setdefault((r["ticker"], r["end"], r["metric"], r["want"]), {})[r["provider"]] = r
    for (t, end, m, want), c in cells.items():
        def cell(r):
            if r["got"] is None:
                return "missing"
            d = f" ({(r['got'] - want) / abs(want):+.1%})" if want and r["mark"] == "MISS" else ""
            return f"{num(r['got'])} {r['mark']}{d}{' flagged' if r['flagged'] else ''}"
        out.append(f"| {t} | {end} | {m} | {num(want)} | " + " | ".join(cell(c[n]) for n in names) + " |")
    out += ["", "| Source | ok | wrong | missing | wrong but flagged | right but flagged |", "|---" * 6 + "|"]
    for n in names:
        mine = [r for r in annual if r["provider"] == n]
        k = [r["mark"] for r in mine]

        def flag(m):
            return sum(r["flagged"] for r in mine if r["mark"] == m)
        out.append(f"| {n} | {k.count('ok')} | {k.count('MISS')} | {k.count('missing')} | {flag('MISS')} | {flag('ok')} |")
    good = sum(any(r["mark"] == "ok" for r in c.values()) for c in cells.values())
    out += ["", f"At least one source is right for {good} of {len(cells)} figures.", "", "Notes on misses:", ""]
    out += sorted({f"- {r['provider']} {r['ticker']} {r['end']}: {r['note']}" for r in annual if r["mark"] != "ok" and r["note"]})
    if quarter:
        names = list(quarter[0]["got"])
        out += ["", "## Latest quarter both sources have (source against source)", "",
                f"| Company | Quarter | Figure | {names[0]} | {names[1]} | Agree? | Newest quarter ({names[0]} / {names[1]}) |",
                "|---" * 7 + "|"]
        out += [f"| {r['ticker']} | {r['end']} | {r['metric']} | {num(r['got'][names[0]])} | {num(r['got'][names[1]])} | "
                f"{r['mark']} | {r['newest'][names[0]]} / {r['newest'][names[1]]} |" for r in quarter]
    if errors:
        out += ["", "## Errors", ""] + [f"- {e}" for e in errors]
    return "\n".join(out) + "\n"


def watchlist_report():
    """Per stock: the last year and last twelve months; '?' = check in the filing, '-' = missing."""
    home = os.environ.get("VJ_DIR") or os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(home, "watchlist.json")) as f:
        tickers = [s["ticker"] for s in json.load(f)["stocks"]]
    src = providers.FUNDAMENTALS["combined"]()
    data, errors = {}, []
    for period, limit in (("annual", 1), ("quarterly", 4)):
        d, e = fetch(tickers, [src], period, limit)
        errors += e
        data.update({(t, period): s for (t, _), s in d.items()})
    figures = list(METRICS) + ["ebitda"]
    head = "| Stock | Period | Currency | " + " | ".join(figures) + " | To check |"
    out = ["# Combined source, whole watchlist", "", "Millions. `?` = the sources disagree or a part is unconfirmed: check the filing. `-` = missing.", "",
           head, "|---" * (4 + len(figures)) + "|"]
    for t in tickers:
        year = data[t, "annual"][-1] if data[t, "annual"] else None
        for label, s in (("year", year), ("12 months", ttm(data[t, "quarterly"]))):
            if s is None:
                out.append(f"| {t} | {label} | " + "| - " * (1 + len(figures)) + "| |")
                continue
            cells = [num(value(s, m)) + ("?" if s.doubtful(m) else "") for m in figures]
            todo = [f"{k}: {num(x and x / 1e6)} or {num(y and y / 1e6)}" for k, (x, y) in s.conflicts.items()]
            todo += [n for n in s.notes if n != "no diluted shares given" or label == "year"]
            out.append(f"| {t} | {label} {s.end} | {s.currency} | " + " | ".join(cells) + f" | {'; '.join(todo)} |")
    if errors:
        out += ["", "## Errors", ""] + [f"- {e}" for e in errors]
    return "\n".join(out) + "\n"


def finish(text, path):
    print(text)
    if path:
        with open(path, "w") as f:
            f.write(text)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tickers", nargs="*")
    ap.add_argument("--out")
    ap.add_argument("--watchlist", action="store_true")
    a = ap.parse_args()
    ref = reference()
    unknown = set(a.tickers) - set(ref)
    if unknown:
        ap.error(f"no reference figures for {sorted(unknown)}; add them to providers/reference.json")
    ref = {t: r for t, r in ref.items() if not a.tickers or t in a.tickers}
    if a.watchlist:
        return finish(watchlist_report(), a.out)
    provs = [c() for c in providers.FUNDAMENTALS.values()]
    annual, e1 = run_annual(ref, provs)
    quarter, e2 = run_latest_quarter(ref, provs[:2])
    finish(report(annual, quarter, e1 + e2, [p.name for p in provs]), a.out)
    return 1 if e1 or e2 else 0


if __name__ == "__main__":
    raise SystemExit(main())
