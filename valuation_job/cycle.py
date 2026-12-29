#!/usr/bin/env python3
"""Chip-cycle check: is a Base case built on boom-time margins? A warning only; never changes values, triggers or alerts.

Idea from FinRobot's through-cycle normalization: the median EBITDA margin over up to 12 fiscal years stands for a
normal year. check() compares the Base case's last forecast year with it, and revalues Base with that normal margin in
every forecast year (sales, exit multiple and everything else unchanged).

  cycle.py          refresh cycle_history.json entries older than MAX_AGE days (a daily pipeline step)
  cycle.py --all    refresh everything

A failed fetch keeps the old entry and exits 1. The stocks, and corrections with their sources, are in cycle_inputs.json.
Limits: a company whose business really changed looks 'high' too, so read the result as a question, not a verdict.
"""
import copy
import datetime as dt
import json
import os
import statistics
import sys

VJ = os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [VJ, os.path.join(VJ, "builders")]
INPUTS, HISTORY = os.path.join(VJ, "cycle_inputs.json"), os.path.join(VJ, "cycle_history.json")
WINDOW = 12     # fiscal years
MIN_YEARS = 6   # fewer cannot cover a boom and a bust
HIGH_GAP = 0.10 # Base margin this far above normal: marked high
MAX_AGE = 30    # days; annual results change once a year


def margins(statements, fix):
    """[{end, margin}] oldest first, leaving out years without revenue, operating profit or D&A."""
    out = []
    for s in statements:
        rev = s.revenue or fix.get("revenue", {}).get(s.end, 0) * 1e6
        if rev and s.op is not None and s.da is not None:
            out.append({"end": s.end, "margin": round((s.op + s.da - fix.get("one_off", {}).get(s.end, 0) * 1e6) / rev, 4)})
    return out[-WINDOW:]


def check(cfg, years):
    """The comparison for one stock, or {'years': n} when the history is too short to judge."""
    from diagnostics import eval_dcf
    m = [y["margin"] for y in years]
    if len(m) < MIN_YEARS:
        return {"years": len(m)}
    normal, base = statistics.median(m), eval_dcf(cfg)
    model = [e / r for e, r in zip(base["ebitdas"], base["revs"])]
    c = copy.deepcopy(cfg)
    gm = c["cases"]["BASE"]["v"][1]
    c["cases"]["BASE"]["v"][1] = [g + normal - x for g, x in zip(gm, model)]
    return {"years": len(m), "normal": round(normal, 3), "low": min(m), "peak": max(m), "model": round(model[-1], 3),
            "value_at_normal": round(eval_dcf(c)["px"], 2), "high": round(model[-1] - normal, 3) >= HIGH_GAP,
            "above_peak": model[-1] > max(m)}


def main(argv):
    from providers import fundamentals_for, symbol
    day = os.environ.get("VAL_TODAY", dt.date.today().isoformat())
    stocks = json.load(open(INPUTS))["stocks"] if os.path.exists(INPUTS) else {}  # created by setup.sh
    held = {s["ticker"] for s in json.load(open(os.path.join(VJ, "watchlist.json")))["stocks"]}
    data = json.load(open(HISTORY)) if os.path.exists(HISTORY) else {}
    data = {t: v for t, v in data.items() if t in stocks}  # a stock taken off the list loses the check
    old = lambda t: t not in data or (dt.date.fromisoformat(day) - dt.date.fromisoformat(data[t]["fetched"])).days > MAX_AGE
    todo, bad = [t for t in stocks if t in held and ("--all" in argv or old(t))], []
    for t in todo:
        try:
            sym = symbol(t)
            years = margins(fundamentals_for(sym).statements(sym, "annual", WINDOW + 2), stocks[t])
            if len(years) < len(data.get(t, {}).get("years", [])):
                raise ValueError(f"only {len(years)} usable years, had {len(data[t]['years'])}")
            data[t] = {"fetched": day, "years": years}
        except Exception as e:
            bad.append(f"{t} ({type(e).__name__}: {e})")
    with open(HISTORY + ".tmp", "w") as f:
        json.dump(data, f, indent=1)
        f.write("\n")
    os.replace(HISTORY + ".tmp", HISTORY)
    print(f"chip cycle: {len(todo) - len(bad)} refreshed, {len(bad)} failed" + (": " + "; ".join(bad) if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
