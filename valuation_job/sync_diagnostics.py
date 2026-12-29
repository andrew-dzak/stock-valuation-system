#!/usr/bin/env python3
"""Recompute the Reverse DCF / model-risk diagnostics for every cfg stock from its current model, and
the quality grade from its reported results (fundamentals.json).

Runs in the daily pipeline after Opus, so Python, helper and Opus refreshes all end with diagnostics that match the
saved Base value. Also logs each new value (with a fingerprint of its valuation method) to
logs/valuation_history.jsonl, which momentum.py reads. Never changes values, triggers or alerts.

If the cfg no longer reproduces the saved Base or price, the old diagnostics are kept but marked `diagnostics_stale`,
and the script exits 1 so the pipeline reports it.
"""
import importlib
import json
import os
import sys

VJ = os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [VJ, os.path.join(VJ, "builders")]
import cycle  # noqa: E402
from apply_results import _write_json, today  # noqa: E402
from diagnostics import analyze_cfg, eval_dcf  # noqa: E402
from quality import grade  # noqa: E402


def check(cfg, s):
    """Why cfg does not match the saved model values, or '' if it does."""
    if abs(float(cfg["price"]) / s["price_at_model"] - 1) > 0.005:
        return f"cfg price {cfg['price']} != price_at_model {s['price_at_model']}"
    for case in ("BEAR", "BASE", "BULL"):
        got, want = eval_dcf(cfg, case)["px"], s[case.lower()]
        if abs(got - want) > max(0.02, 0.005 * abs(want)):
            return f"cfg {case} {got:.2f} != saved {want}"
    return ""


def sync(wl, load_cfg, last_rows, day, fin=None, hist=None):
    """Update wl in place; fin is fundamentals.json, hist is cycle_history.json. Returns (new history rows, {ticker: reason} for stale stocks)."""
    rows, stale = [], {}
    reg = wl.get("regime") or {}
    for s in wl["stocks"]:
        t = s["ticker"]
        try:
            cfg = load_cfg(t)
            if cfg is None:  # standalone builder: no company diagnostics
                continue
            cfg = dict(cfg, date=s["model_date"])  # value the model on its own date, not today's
            why = check(cfg, s)
            diag = None if why else analyze_cfg(cfg)
            if diag and t in (hist or {}):
                diag["cycle"] = cycle.check(cfg, hist[t]["years"])
        except Exception as e:
            why, diag = f"{type(e).__name__}: {e}", None
        qual = grade(((fin or {}).get(t) or {}).get("years"))  # reported results, so valid even if the model is stale
        if why:
            s["diagnostics"] = dict(s.get("diagnostics") or {}, quality=qual)
            s["diagnostics_stale"] = {"date": day, "reason": why}
            stale[t] = why
            continue
        s.pop("diagnostics_stale", None)
        s["diagnostics"] = dict(diag, quality=qual)
        row = {"date": s["model_date"], "ticker": t, "bear": s["bear"], "base": s["base"], "bull": s["bull"],
               "price": s["price_at_model"], "regime_mult": reg.get("trigger_multiplier"),
               "epoch": reg.get("epoch_date"), "method": diag["method"]}
        if last_rows.get(t) != row:
            rows.append(row)
    return rows, stale


def _load_cfg(t):
    if not os.path.exists(os.path.join(VJ, "builders", f"cfg_{t.lower()}.py")):
        return None
    return importlib.import_module(f"cfg_{t.lower()}").CFG


def main():
    wlp, hp = os.path.join(VJ, "watchlist.json"), os.path.join(VJ, "logs", "valuation_history.jsonl")
    wl, last = json.load(open(wlp)), {}
    if os.path.exists(hp):
        for line in open(hp):
            try:
                r = json.loads(line)
                last[r["ticker"]] = r
            except (ValueError, KeyError):
                continue
    fp = os.path.join(VJ, "fundamentals.json")
    fin = json.load(open(fp)) if os.path.exists(fp) else {}
    hist = json.load(open(cycle.HISTORY)) if os.path.exists(cycle.HISTORY) else {}
    rows, stale = sync(wl, _load_cfg, last, today(), fin, hist)
    _write_json(wlp, wl)
    with open(hp, "a") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    print(f"diagnostics: {len(wl['stocks'])} stocks, {len(rows)} history rows added, {len(stale)} stale")
    for t, why in stale.items():
        print(f"- {t} STALE: {why}")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
