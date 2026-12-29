#!/usr/bin/env python3
"""Run the multi-method cross-check for today's refreshed stocks that have a crosscheck config.

Writes logs/crosscheck_<TODAY>.json = {"ran", "new_flags", "results"} and prints "ESCALATE <T> ..." for a flag
that is new since the last run (a new cross-check flag wakes Opus). Never changes DCFs or triggers.
"""
import datetime as dt, json, os, subprocess, sys


def main():
    vj = os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__)))
    today = os.environ.get("VAL_TODAY", dt.date.today().isoformat())
    wl = lambda: {s["ticker"]: s for s in json.load(open(os.path.join(vj, "watchlist.json")))["stocks"]}
    try:
        res = json.load(open(os.path.join(vj, "logs", f"auto_{today}.json")))["results"]
    except (FileNotFoundError, ValueError):
        res = []
    ok = [r["ticker"] for r in res if r.get("status") == "OK"]
    tick = [t for t in ok if os.path.exists(os.path.join(vj, "crosscheck", "configs", f"{t}.json"))]
    out = {"ran": tick, "new_flags": [], "results": {}}
    if tick:
        before = {t: bool(wl().get(t, {}).get("cross_check", {}).get("flag")) for t in tick}
        p = subprocess.run([sys.executable, os.path.join(vj, "crosscheck", "run_crosscheck.py"), *tick],
                           env=dict(os.environ, VAL_DATE=today), capture_output=True, text=True, timeout=1800)
        print(p.stdout[-2000:], p.stderr[-1000:], sep="\n")
        after = wl()
        for t in tick:
            cc = after.get(t, {}).get("cross_check", {})
            out["results"][t] = {k: cc.get(k) for k in ("other_bear", "other_base", "other_bull", "dcf_base", "gap_vs_dcf", "flag", "status")}
            if cc.get("flag") and not before[t]:
                out["new_flags"].append(t)
                print(f"ESCALATE {t} new cross-check flag (gap {cc.get('gap_vs_dcf')})")
    json.dump(out, open(os.path.join(vj, "logs", f"crosscheck_{today}.json"), "w"), indent=2)
    return out


if __name__ == "__main__":
    main()
