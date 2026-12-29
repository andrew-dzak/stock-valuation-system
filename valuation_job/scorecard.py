#!/usr/bin/env python3
"""Performance scorecard: freezes the model's predictions and later compares them with what happened.

  python3 scorecard.py            daily step: freeze if a new month or model version started, then score
  python3 scorecard.py --freeze   freeze now (once per ticker, date and version; rows are never rewritten)

performance/predictions.jsonl  frozen predictions (append-only; removed holdings stay in the score)
performance/alerts.jsonl       each time a price reaches a live alert (append-only)
performance/results.json       latest scores, shown on the dashboard's Performance tab

Returns are total returns in USD, minus the S&P 500 (SPY) or the row's sector fund over the same days.
Never changes values, triggers or alerts.
"""
import datetime as dt
import json
import math
import os
import re
import statistics as st
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

VJ = os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, VJ)
from providers.yahoo import crumb_session  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0"}
MIN_DAYS = 20          # younger predictions are listed but not averaged
VERDICT_DAYS = 180     # below this the page says it is too early to judge
HORIZONS = {"1m": 30, "3m": 91, "6m": 182, "12m": 365}
FX = {"EUR": "EURUSD=X", "JPY": "JPYUSD=X", "GBP": "GBPUSD=X"}


def sectors():
    """{ticker: benchmark fund} from the optional "sector_etf" field of each stock and ETF; the rest use SPY."""
    items = []
    for p, k in (("watchlist.json", "stocks"), (os.path.join("dashboard", "etfs.json"), "etfs")):
        if os.path.exists(path(p)):
            with open(path(p)) as f:
                items += json.load(f).get(k, [])
    return {s["ticker"]: s["sector_etf"] for s in items if s.get("sector_etf")}


def path(*p):
    return os.path.join(VJ, *p)


def read_jsonl(p):
    if not os.path.exists(p):
        return []
    with open(p) as f:
        return [json.loads(x) for x in f if x.strip()]


def append_jsonl(p, rows):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "a") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def fetch(symbol, rng="5y"):
    """{date: (close, adjusted close)} from Yahoo."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?range={rng}&interval=1d"
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        res = json.load(r)["chart"]["result"][0]
    close = res["indicators"]["quote"][0]["close"]
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or close
    out = {}
    for t, c, a in zip(res["timestamp"], close, adj):
        if c is not None and a is not None:
            out[dt.datetime.fromtimestamp(t, dt.UTC).strftime("%Y-%m-%d")] = (c, a)
    if not out:
        raise ValueError(f"no closes for {symbol}")
    return out


def forward_eps(symbols):
    """Yahoo forward EPS per share; {} if unavailable (the simple P/E benchmark is then left empty)."""
    try:
        op, crumb = crumb_session()
        q = urllib.parse.urlencode({"symbols": ",".join(symbols), "crumb": crumb})
        url = f"https://query1.finance.yahoo.com/v7/finance/quote?{q}"
        try:
            res = json.load(op.open(url, timeout=20))
        except Exception:  # noqa: BLE001 - once more: a frozen row cannot be filled in later
            time.sleep(3)
            res = json.load(op.open(url, timeout=20))
        return {x["symbol"]: x["epsForward"] for x in res["quoteResponse"]["result"] if x.get("epsForward") is not None}
    except Exception as e:  # noqa: BLE001 - optional input
        print(f"forward EPS unavailable: {e}", file=sys.stderr)
        return {}


def at(series, day):
    """Last date on or before `day`."""
    days = [d for d in series if d <= day]
    return max(days) if days else None


# ---------- freezing ----------
def label_year(x):
    m = re.search(r"(20\d\d)\s*[AE]?\b", str(x or ""))
    return int(m.group(1)) if m else None


def forecasts(model_path, fund_years):
    """Base-case sales forecasts as cumulative growth since the last reported year, plus raw EBITDA/EBIT/cash flow."""
    from openpyxl import load_workbook
    if not fund_years or not os.path.exists(model_path):
        return None
    wb = load_workbook(model_path, data_only=True, read_only=False)
    if "DCF" not in wb.sheetnames:
        return None
    rows = {str(r[0].value).strip(): r for r in wb["DCF"].iter_rows(max_col=9) if r[0].value}
    rev = rows.get("Revenue")
    if rev is None:
        return None
    head = wb["DCF"][rev[0].row - 1]
    cols = {i: [label_year(head[i].value), str(head[i].value or ""), rev[i].value] for i in range(3, 9)}
    if cols[3][0] is None and cols[4][0]:
        cols[3][:2] = [cols[4][0] - 1, "A"]
    last = fund_years[-1]
    by_year = {int(y["end"][:4]): y for y in fund_years}
    # A fiscal year can end in the next calendar year (FY2025 ending in January 2026).
    shift = 0
    for y, _, v in cols.values():
        near = lambda k: k in by_year and by_year[k]["rev"] and v and abs(v * 1e6 / by_year[k]["rev"] - 1) < 0.01
        if y and near(y + 1) and not near(y):
            shift = 1
    # Anchor: the model's own figure for the last reported year (keeps currency and definitions consistent).
    anchor = next((v for y, _, v in cols.values() if y and y + shift == int(last["end"][:4]) and v), None)
    if not anchor:
        anchor = last["rev"] / 1e6
    if not anchor:
        return None
    prev = fund_years[-2]["rev"] if len(fund_years) > 1 else None
    naive = last["rev"] / prev - 1 if prev and prev > 0 else None
    since = int(last["end"][:4])
    # The model may already hold a newer reported year than Yahoo: start from that one instead.
    newer = [(y + shift, v) for y, lab, v in cols.values() if y and v and y + shift > since and re.search(r"\dA\b", lab)]
    if newer:
        before = next((v for y, _, v in cols.values() if y and v and y + shift == newer[-1][0] - 1), None)
        since, anchor = newer[-1]
        naive = anchor / before - 1 if before else None
    out = []
    for i, (y, lab, v) in cols.items():
        k = (y or 0) + shift - since
        if not y or not v or k < 1 or re.search(r"\dA\b", lab):
            continue
        row = {"end": f"{y + shift}{last['end'][4:]}", "sales_growth": round(v / anchor - 1, 5),
               "simple_growth": round((1 + naive) ** k - 1, 5) if naive is not None else None, "sales_m": round(v, 2)}
        for name, key in (("EBITDA", "ebitda_m"), ("EBIT", "ebit_m"), ("Unlevered free cash flow", "fcf_m")):
            c = rows.get(name)
            if c is not None and isinstance(c[i].value, (int, float)):
                row[key] = round(c[i].value, 2)
        out.append(row)
    return {"since": f"{since}{last['end'][4:]}", "years": out} if out else None


def freeze(today, existing, force=False):
    w = json.load(open(path("watchlist.json")))
    version = (w.get("regime") or {}).get("epoch_date") or "unknown"
    if not force and any(r["version"] == version and r["date"][:7] == today[:7] for r in existing):
        return []
    seen = {(r["ticker"], r["date"], r["version"]) for r in existing}
    fund = json.load(open(path("fundamentals.json"))) if os.path.exists(path("fundamentals.json")) else {}
    items = [dict(s, kind="stock") for s in w["stocks"]]
    if os.path.exists(path("dashboard", "etfs.json")):
        items += [dict(e, kind="etf", current_trigger=e["trigger"]) for e in json.load(open(path("dashboard", "etfs.json")))["etfs"]]
    eps = forward_eps([s["yahoo"] for s in items])
    rows, failed = [], []
    for s in items:
        if (s["ticker"], today, version) in seen:
            continue
        try:
            px = fetch(s["yahoo"], "1mo")
        except Exception as e:  # noqa: BLE001
            failed.append(f"{s['ticker']}: {e}")
            continue
        day = at(px, today)
        close = px[day][0]
        ey = eps.get(s["yahoo"])
        if ey is None and s.get("fwd_pe"):
            ey = close / s["fwd_pe"]
        years = (fund.get(s["ticker"]) or {}).get("years")
        rows.append({
            "date": today, "price_date": day, "version": version, "source": "scorecard.py", "ticker": s["ticker"],
            "name": s["name"].split(" (")[0], "kind": "etf" if s.get("asset_type") == "etf" else s["kind"], "currency": s["currency"],
            "yahoo": s["yahoo"], "price": round(close, 4), "bear": s["bear"], "base": s["base"], "bull": s["bull"],
            "trigger": s["current_trigger"], "method": (s.get("diagnostics") or {}).get("method"),
            "forward_ey": round(ey / close, 5) if ey is not None else None,
            "forecast": forecasts(path("..", s["model_file"]), years) if s["kind"] == "stock" else None})
    if failed:
        # All or nothing: a half-frozen month would never be completed.
        raise SystemExit("NOT FROZEN, prices missing: " + "; ".join(failed))
    append_jsonl(path("performance", "predictions.jsonl"), rows)
    return rows


# ---------- scoring ----------
def ranks(v):
    order, r = sorted(range(len(v)), key=lambda i: v[i]), [0.0] * len(v)
    i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2
        i = j + 1
    return r


def rank_corr(a, b):
    if len(a) < 5 or len(set(a)) < 2 or len(set(b)) < 2:
        return None
    return round(st.correlation(ranks(a), ranks(b)), 2)


def usd_return(series, fx, start, end):
    a, b = at(series, start), at(series, end)
    if not a or not b:
        return None
    r = series[b][1] / series[a][1]
    if fx:
        fa, fb = at(fx, start), at(fx, end)
        if not fa or not fb:
            return None
        r *= fx[fb][0] / fx[fa][0]
    return r - 1


def score_rows(preds, px, today, old):
    """One result per frozen prediction. A ticker that stopped trading keeps its last known result."""
    out = []
    for p in preds:
        key = f"{p['ticker']}|{p['date']}|{p['version']}"
        s = px.get(p["yahoo"])
        r = {"key": key, "ticker": p["ticker"], "name": p["name"], "kind": p["kind"], "date": p["date"], "version": p["version"],
             "upside": round(p["base"] / p["price"] - 1, 4), "forward_ey": p.get("forward_ey"), "sector": sectors().get(p["ticker"], "SPY")}
        ret = usd_return(s, px.get(FX.get(p["currency"])), p["price_date"], today) if s and (p["currency"] == "USD" or px.get(FX.get(p["currency"]))) else None
        if ret is None:
            if key in old:
                out.append(dict(old[key], stale=True))
            else:
                out.append(dict(r, days=0, ret=None, stale=True))
            continue
        last = at(s, today)
        r["days"] = (dt.date.fromisoformat(last) - dt.date.fromisoformat(p["price_date"])).days
        r["ret"] = round(ret, 4)
        for name, b in (("vs_spy", "SPY"), ("vs_sector", r["sector"])):
            br = usd_return(px[b], None, p["price_date"], last) if b in px else None
            r[name] = round(ret - br, 4) if br is not None else None
        r["h"] = {}
        for h, n in HORIZONS.items():
            end = (dt.date.fromisoformat(p["price_date"]) + dt.timedelta(days=n)).isoformat()
            if end <= last:
                a, b = usd_return(s, px.get(FX.get(p["currency"])), p["price_date"], end), usd_return(px["SPY"], None, p["price_date"], end)
                if a is not None and b is not None:
                    r["h"][h] = round(a - b, 4)
                if h == "12m":
                    # Splits: compare on the price path since the freeze, not the raw later price.
                    then = p["price"] * s[at(s, end)][0] / s[at(s, p["price_date"])][0]
                    r["in_range"] = p["bear"] <= then <= p["bull"]
        out.append(r)
    return out


def group(rows, field="vs_spy"):
    v = [r[field] for r in rows if r.get(field) is not None]
    return {"n": len(v), "mean": round(st.mean(v), 4), "median": round(st.median(v), 4), "beat": sum(x > 0 for x in v)} if v else {"n": 0}


def summarise(rows):
    """Scores per freeze (version + month); averages use only predictions at least MIN_DAYS old."""
    out = []
    for key in sorted({(r["version"], r["date"][:7]) for r in rows}):
        all_rows = [r for r in rows if (r["version"], r["date"][:7]) == key]
        ok = [r for r in all_rows if r["days"] >= MIN_DAYS and r.get("vs_spy") is not None]
        pe = [r for r in ok if r.get("forward_ey") is not None]
        out.append({
            "version": key[0], "month": key[1], "from": min(r["date"] for r in all_rows), "n": len(all_rows), "scored": len(ok),
            "days": max((r["days"] for r in all_rows), default=0),
            "cheap": group([r for r in ok if r["upside"] > 0]), "expensive": group([r for r in ok if r["upside"] <= 0]),
            "cheap_sector": group([r for r in ok if r["upside"] > 0], "vs_sector"),
            "expensive_sector": group([r for r in ok if r["upside"] <= 0], "vs_sector"),
            "rank": rank_corr([r["upside"] for r in ok], [r["vs_spy"] for r in ok]),
            "rank_sector": rank_corr([r["upside"] for r in ok if r.get("vs_sector") is not None], [r["vs_sector"] for r in ok if r.get("vs_sector") is not None]),
            "rank_pe": rank_corr([r["forward_ey"] for r in pe], [r["vs_spy"] for r in pe]),
            "rank_model_same": rank_corr([r["upside"] for r in pe], [r["vs_spy"] for r in pe]),
            "in_range": [sum(r["in_range"] for r in all_rows if "in_range" in r), sum("in_range" in r for r in all_rows)]})
    return out


def near_end(years, end):
    """Reported year ending within 20 days of `end` (52/53-week years move a little)."""
    day = dt.date.fromisoformat(end.replace("-02-29", "-02-28"))
    return next((v for e, v in years.items() if v["rev"] and abs((dt.date.fromisoformat(e) - day).days) <= 20), None)


def score_forecasts(preds, fund, old):
    """Sales forecasts against reported sales. The first reported figure is kept, so later restatements don't change a score."""
    done = {f["key"]: f for f in old}
    for p in preds:
        fc = p.get("forecast")
        years = {y["end"]: y for y in (fund.get(p["ticker"]) or {}).get("years", [])}
        base = near_end(years, fc["since"]) if fc else None
        if not base:
            continue
        for y in fc["years"]:
            key = f"{p['ticker']}|{p['date']}|{y['end']}"
            hit = near_end(years, y["end"])
            if key in done or hit is None:
                continue
            actual = hit["rev"] / base["rev"]
            done[key] = {"key": key, "ticker": p["ticker"], "frozen": p["date"], "version": p["version"], "end": hit["end"],
                         "forecast": y["sales_growth"], "actual": round(actual - 1, 5), "error": round((1 + y["sales_growth"]) / actual - 1, 5),
                         "simple_error": round((1 + y["simple_growth"]) / actual - 1, 5) if y["simple_growth"] is not None else None}
    return list(done.values())


def log_alerts(stocks, px, today):
    """Log a live alert when the price first reaches it; it can log again only after the price has been above it."""
    p = path("performance", "alerts.jsonl")
    log = read_jsonl(p)
    state = {}
    for e in log:
        state[e["ticker"]] = e["event"]
    new = []
    for s in stocks:
        if s.get("alert_paused") or not s.get("alert_id") or s["yahoo"] not in px:
            continue
        day = at(px[s["yahoo"]], today)
        close = px[s["yahoo"]][day][0]
        hit = close <= s["current_trigger"]
        if hit != (state.get(s["ticker"]) == "hit"):
            new.append({"event": "hit" if hit else "reset", "ticker": s["ticker"], "date": today, "price_date": day, "price": round(close, 4),
                        "trigger": s["current_trigger"], "currency": s["currency"], "yahoo": s["yahoo"], "base": s["base"]})
    append_jsonl(p, new) if new else None
    return log + new


def score_alerts(log, px, today):
    out = []
    for e in (x for x in log if x["event"] == "hit"):
        s, fx = px.get(e["yahoo"]), px.get(FX.get(e["currency"]))
        ret = usd_return(s, fx, e["price_date"], today) if s and (e["currency"] == "USD" or fx) else None
        spy = usd_return(px["SPY"], None, e["price_date"], today)
        out.append({"ticker": e["ticker"], "date": e["price_date"], "price": e["price"], "currency": e["currency"], "trigger": e["trigger"],
                    "ret": round(ret, 4) if ret is not None else None,
                    "vs_spy": round(ret - spy, 4) if ret is not None and spy is not None else None})
    return out


def main(argv):
    today = os.environ.get("VAL_TODAY") or dt.date.today().isoformat()
    preds = read_jsonl(path("performance", "predictions.jsonl"))
    new = freeze(today, preds, force="--freeze" in argv)
    preds += new
    rp = path("performance", "results.json")
    old = json.load(open(rp)) if os.path.exists(rp) else {}
    stocks = json.load(open(path("watchlist.json")))["stocks"]
    symbols = sorted({p["yahoo"] for p in preds} | {s["yahoo"] for s in stocks} | {"SPY"} | set(sectors().values())
                     | {FX[p["currency"]] for p in preds if p["currency"] in FX})

    def get(sym):
        for k in range(2):
            try:
                return sym, fetch(sym)
            except Exception as e:  # noqa: BLE001
                err = e
        print(f"no prices for {sym}: {err}", file=sys.stderr)
        return sym, None
    with ThreadPoolExecutor(5) as ex:
        px = {k: v for k, v in ex.map(get, symbols) if v}
    if "SPY" not in px:
        raise SystemExit("SPY prices missing; results left unchanged")
    fund = json.load(open(path("fundamentals.json"))) if os.path.exists(path("fundamentals.json")) else {}
    rows = score_rows(preds, px, today, {r["key"]: r for r in old.get("rows", [])})
    res = {"updated": today, "min_days": MIN_DAYS, "verdict_days": VERDICT_DAYS, "summary": summarise(rows),
           "rows": rows, "forecasts": score_forecasts(preds, fund, old.get("forecasts", [])),
           "forecasts_waiting": len({p["ticker"] for p in preds if p.get("forecast")}),
           "alerts": score_alerts(log_alerts(stocks, px, today), px, today)}
    tmp = rp + ".tmp"
    with open(tmp, "w") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
    os.replace(tmp, rp)
    print(f"scorecard: {len(new)} new predictions frozen, {len(rows)} tracked, {len(res['forecasts'])} sales forecasts checked, {len(res['alerts'])} alerts reached")


if __name__ == "__main__":
    main(sys.argv[1:])
