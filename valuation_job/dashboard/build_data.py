#!/usr/bin/env python3
"""Build the stock-alert dashboard's data files from watchlist.json, one_off_alerts.json and Yahoo closes.

Writes out/alerts.json (one row per alert) and out/price_history.json (3 months of daily closes).
Exits non-zero if any ticker's prices could not be fetched, so nothing half-built gets uploaded.
"""
import datetime as dt
import json
import pathlib
import sys
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "out"
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))
import momentum  # noqa: E402


def fetch(yahoo):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo}?range=3mo&interval=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        res = json.load(r)["chart"]["result"][0]
    closes = res["indicators"]["quote"][0]["close"]
    pts = [(dt.datetime.fromtimestamp(t, dt.UTC).strftime("%Y-%m-%d"), round(c, 4))
           for t, c in zip(res["timestamp"], closes) if c is not None]
    # Yahoo sometimes leaves the newest daily bar null for hours after the close; its quote already has that price.
    m = res["meta"]
    if closes and closes[-1] is None and m.get("regularMarketPrice") and m.get("regularMarketTime"):
        day = dt.datetime.fromtimestamp(m["regularMarketTime"], dt.UTC).strftime("%Y-%m-%d")
        if day == dt.datetime.fromtimestamp(res["timestamp"][-1], dt.UTC).strftime("%Y-%m-%d"):
            pts.append((day, round(m["regularMarketPrice"], 4)))
    if not pts:
        raise ValueError(f"no closes for {yahoo}")
    return pts


SHORT = {"Dividend discount model (total payout)": "payout DDM", "Dividend discount model": "DDM",
         "Trading multiples (average)": "peer multiples", "Residual income model": "RIM",
         "Sum of the parts": "SOTP", "Precedent transactions": "precedents"}


def xc_summary(xc):
    """Cross-check (other valuation methods) summary for the dashboard, or None if the stock has none."""
    if not xc:
        return None
    if xc.get("status") != "OK":
        return dict(status="FAILED", date=xc.get("date"))
    return dict(status="OK", date=xc["date"], bear=xc["other_bear"], base=xc["other_base"], bull=xc["other_bull"],
                gap=xc["gap_vs_dcf"], flag=xc["flag"], methods=[SHORT.get(m, m) for m in xc["methods"] if not m.startswith("DCF")],
                failed_since=(xc.get("last_failure") or {}).get("date"))


def main():
    watch = json.loads((HERE.parent / "watchlist.json").read_text())
    mom_map = momentum.all_momentum(str(HERE.parent))
    rows = []
    for s in watch["stocks"]:
        is_etf = s.get("asset_type") == "etf"
        row = dict(ticker=s["ticker"], name=s["name"].split(" (")[0], currency=s["currency"], yahoo=s["yahoo"],
                   trigger=s["current_trigger"], pending_trigger=s.get("pending_trigger"),
                   bear=s["bear"], base=s["base"], bull=s["bull"],
                   rule=s["trigger_rule"].split(" (")[0], model_date=s["model_date"],
                   next_event=s.get("next_report_hint", "").split(";")[0],
                   list="ETF" if is_etf else "Watchlist", asset_type="etf" if is_etf else "stock",
                   risk=s.get("risk_note", ""), xc=xc_summary(s.get("cross_check")), tag=s.get("tag", ""),
                   diagnostics=s.get("diagnostics"), diag_stale=bool(s.get("diagnostics_stale")), mom=mom_map.get(s["ticker"]))
        if is_etf:
            row["etf"] = dict(region="", expense_ratio=None, fwd_pe=None, div_yield=None, aum_b=None) | (s.get("etf") or {})
        rows.append(row)
    for a in json.loads((HERE / "one_off_alerts.json").read_text())["alerts"]:
        rows.append(dict(ticker=a["ticker"], name=a["name"], currency=a["currency"], yahoo=a["yahoo"],
                         trigger=a["trigger"], bear=a["bear"], base=a["base"], bull=a["bull"],
                         rule=a["rule"], model_date=a["model_date"], next_event="", list="One-off",
                         asset_type="stock", tag=""))
    etf_path = HERE / "etfs.json"
    if etf_path.exists():
        for e in json.loads(etf_path.read_text()).get("etfs", []):
            rows.append(dict(ticker=e["ticker"], name=e["name"], currency=e["currency"], yahoo=e["yahoo"],
                             trigger=e["trigger"], bear=e["bear"], base=e["base"], bull=e["bull"],
                             rule=e["rule"], model_date=e["model_date"], next_event=e.get("next_event", ""),
                             list="ETF", asset_type="etf", risk=e.get("risk_note", ""), tag="",
                             etf=dict(region=e.get("region", ""), expense_ratio=e.get("expense_ratio"),
                                      fwd_pe=e.get("fwd_pe"), div_yield=e.get("div_yield"), aum_b=e.get("aum_b"),
                                      no_alert=True)))
    hist, failed = [], []
    for r in rows:
        try:
            pts = fetch(r["yahoo"])
        except Exception as e:
            failed.append(f"{r['ticker']}: {e}")
            continue
        hist += [dict(ticker=r["ticker"], date=d, close=c) for d, c in pts]
        r["close_date"], r["close"] = pts[-1]
        if r.get("etf") is not None and r.get("base"):
            r["etf"]["discount_to_base"] = round(1.0 - r["close"] / r["base"], 4)
    if failed:
        print("FAILED:", "; ".join(failed), file=sys.stderr)
        sys.exit(1)
    OUT.mkdir(exist_ok=True)
    (OUT / "alerts.json").write_text(json.dumps(rows, indent=1))
    (OUT / "price_history.json").write_text(json.dumps(hist))
    print(f"OK {len(rows)} alerts, {len(hist)} closes; " +
          ", ".join(f"{r['ticker']} {r['close']} ({r['close_date']})" for r in rows))


if __name__ == "__main__":
    main()
