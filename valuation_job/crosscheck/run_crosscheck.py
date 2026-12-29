#!/usr/bin/env python3
"""Cross-check the watchlist DCFs with the multi-method-valuation skill (DDM, multiples, RIM, SOTP, precedents).

For each ticker with a config in crosscheck/configs/<TICKER>.json:
  1. inject the latest Yahoo close as the share price and the stock's current DCF bear/base/bull from watchlist.json
     as an external value;
  2. build <folder>/<TICKER>_CrossCheck_<date>.xlsx with the skill's builder and recalculate it with LibreOffice;
  3. store a summary under the stock's "cross_check" key in watchlist.json:
     the per-method values, the weighted value of the NON-DCF methods, its gap vs the DCF base, and a flag when
     the gap is more than 20%.
It never changes DCF values, triggers, alerts or risk notes.

Usage: run_crosscheck.py [TICKER ...]   (no tickers = every config)
       VAL_DATE=YYYY-MM-DD overrides the date.
"""
import datetime as dt
import importlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
JOB = HERE.parent
ROOT = JOB.parent
SKILL = ROOT / "skills" / "multi-method-valuation" / "scripts"
WATCH = JOB / "watchlist.json"
FLAG_GAP = 0.20
TODAY = os.environ.get("VAL_DATE", dt.date.today().isoformat())


def filled_closes(res):
    """Daily closes; if Yahoo left the newest bar null, use the quote's price when it is from that same day."""
    closes, ts, m = list(res["indicators"]["quote"][0]["close"]), res["timestamp"], res.get("meta", {})
    px, t, off = m.get("regularMarketPrice"), m.get("regularMarketTime"), m.get("gmtoffset", 0)
    if closes and closes[-1] is None and px and t and (t + off) // 86400 == (ts[-1] + off) // 86400:
        closes[-1] = px
    return closes


def yahoo_close(sym):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    r = json.load(urllib.request.urlopen(req, timeout=30))["chart"]["result"][0]
    pairs = [(t, c) for t, c in zip(r["timestamp"], filled_closes(r)) if c is not None]
    t, c = pairs[-1]
    return round(c, 4), dt.datetime.fromtimestamp(t, dt.UTC).date().isoformat()


def sync_with_model(cfg, model, rf, fx=None):
    """For configs with "sync_with_model": take net debt, other claims, the risk-free rate and the exchange rate from
    the DCF model, so the cross-check cannot lag behind it. Company figures typed in GBP keep their GBP value:
    "converted" lists them, all typed at "fx_rate"."""
    opt = cfg.get("sync_with_model")
    if not opt:
        return cfg
    src = f"Source: builders/{opt['model']}.py bridge, read by run_crosscheck.py on {TODAY}: "
    cash = [b for b in model["bridge"] if not b[3] and b[0].lower().startswith("cash")]
    debt = [b for b in model["bridge"] if b[3]]
    other = [b for b in model["bridge"] if not b[3] and b not in cash]
    text = lambda lines: "; ".join(f"{b[0]} {b[1]:,.1f}" for b in lines) or "none"
    m = cfg["market"]
    m["net_debt"] = round(sum(b[1] for b in debt) - sum(b[1] for b in cash), 1)
    m["net_debt_src"] = f"{src}debt ({text(debt)}) less cash ({text(cash)})."
    m["other_deductions"] = round(-sum(b[1] for b in other), 1)
    m["other_deductions_src"] = f"{src}{text(other)}. Negative = adds to equity value."
    cfg["cost_of_equity"].update(rf=rf, rf_src="Source: builders/cfg_common.py RF_USD, read by run_crosscheck.py.")
    if opt.get("fx_rate"):
        for path in opt["converted"]:
            *up, last = path
            d = cfg
            for k in up:
                d = d[k]
            d[last] = round(d[last] * fx / opt["fx_rate"], 4)
            d[f"{last}_src"] += f" Now converted at ${fx:.4f}, the DCF model's rate."
    return cfg


def load_model(name):
    """(CFG, RF_USD, FX or None) of the DCF model."""
    if str(JOB / "builders") not in sys.path:
        sys.path.insert(0, str(JOB / "builders"))
    mod = importlib.import_module(name)
    return mod.CFG, importlib.import_module("cfg_common").RF_USD, getattr(mod, "FX", None)


def run(tk, stock):
    cfg = json.loads((HERE / "configs" / f"{tk}.json").read_text())
    if cfg.get("sync_with_model"):
        cfg = sync_with_model(cfg, *load_model(cfg["sync_with_model"]["model"]))
    px, px_date = yahoo_close(stock["yahoo"])
    scale = cfg.get("price_scale", 1)  # e.g. pence quotes; default none
    cfg["market"]["price"] = round(px * scale, 4)
    cfg["market"]["price_src"] = f"Source: Yahoo Finance close {px_date} ({stock['yahoo']}), fetched by run_crosscheck.py"
    cfg["date"] = TODAY
    dcf_name = f"DCF ({stock['ticker']} model {stock['model_date']})"
    cfg.setdefault("external_values", {})
    cfg["external_values"] = {k: v for k, v in cfg["external_values"].items() if not k.startswith("DCF")}
    cfg["external_values"][dcf_name] = {"bear": stock["bear"], "base": stock["base"], "bull": stock["bull"],
                                        "src": f"Source: watchlist.json DCF values, model {stock['model_date']} ({stock['folder']}/)"}
    w = cfg.setdefault("weights", {})
    w[dcf_name] = cfg.get("dcf_weight", 1)
    out_dir = ROOT / stock["folder"]
    out = out_dir / f"{tk}_CrossCheck_{TODAY}.xlsx"
    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / "cfg.json").write_text(json.dumps(cfg))
    b = subprocess.run(["python3", SKILL / "build_valuation.py", tmp / "cfg.json", out], capture_output=True, text=True)
    if b.returncode:
        raise RuntimeError(f"build failed: {b.stderr.strip() or b.stdout.strip()}")
    meta = json.loads(b.stdout)
    (tmp / "meta.json").write_text(json.dumps(meta))
    c = subprocess.run(["python3", SKILL / "recalc_check.py", out, "120", tmp / "meta.json"], capture_output=True, text=True)
    chk = json.loads(c.stdout)
    shutil.rmtree(tmp, ignore_errors=True)
    if chk["status"] != "success" or not all(s["match"] for s in chk["sensitivity_checks"]):
        raise RuntimeError(f"recalc check failed: {chk['error_summary']} {chk['sensitivity_checks']}")
    methods = {r["method"]: [r["bear"], r["base"], r["bull"], r["weight"]] for r in chk["football_field"]
               if r.get("weight") is not None}
    other = {m: v for m, v in methods.items() if not m.startswith("DCF") and v[3]}
    wsum = sum(v[3] for v in other.values())
    blend = [round(sum(v[i] * v[3] for v in other.values()) / wsum, 2) for i in range(3)] if wsum else [None] * 3
    gap = round(blend[1] / stock["base"] - 1, 3) if blend[1] is not None and stock["base"] else None
    return {"date": TODAY, "file": str(out.relative_to(ROOT)), "price": cfg["market"]["price"], "price_date": px_date,
            "methods": {m: [round(x, 2) for x in v[:3]] for m, v in methods.items()},
            "other_bear": blend[0], "other_base": blend[1], "other_bull": blend[2],
            "dcf_base": stock["base"], "gap_vs_dcf": gap,
            "flag": gap is not None and abs(gap) > FLAG_GAP, "status": "OK", "warnings": meta["warnings"]}


def main():
    watch = json.loads(WATCH.read_text())
    by_tk = {s["ticker"]: s for s in watch["stocks"]}
    tickers = sys.argv[1:] or sorted(p.stem for p in (HERE / "configs").glob("*.json"))
    results = {}
    for tk in tickers:
        if tk not in by_tk or not (HERE / "configs" / f"{tk}.json").exists():
            print(f"{tk}: SKIPPED (no watchlist entry or no config)")
            continue
        try:
            res = run(tk, by_tk[tk])
        except Exception as e:  # keep going; record the failure
            res = {"date": TODAY, "status": "FAILED", "error": str(e)[:500]}
        results[tk] = res
        if res["status"] == "OK":
            print(f"{tk}: DCF base {res['dcf_base']} | other methods {res['other_bear']}/{res['other_base']}/{res['other_bull']} "
                  f"| gap {res['gap_vs_dcf']:+.0%}{'  FLAG' if res['flag'] else ''} | {res['file']}")
        else:
            print(f"{tk}: FAILED {res['error']}")
    # re-read and merge so a concurrent edit to other keys is not lost
    watch = json.loads(WATCH.read_text())
    for s in watch["stocks"]:
        if s["ticker"] in results:
            r = results[s["ticker"]]
            if r["status"] == "FAILED" and s.get("cross_check", {}).get("status") == "OK":
                s["cross_check"]["last_failure"] = r  # keep the last good result visible
            else:
                s["cross_check"] = r
    WATCH.write_text(json.dumps(watch, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
