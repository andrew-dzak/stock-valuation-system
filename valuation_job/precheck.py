#!/usr/bin/env python3
"""Token-free precheck for the valuation job (no Claude).

  precheck.py check   -> logs/precheck_<TODAY>.json: full-refresh rule, Yahoo price moves, SEC EDGAR filings
                         since each model_date, and which stocks are due a second opinion.
  precheck.py decide  -> prints WAKE or QUIET (reads the precheck and logs/screen_<TODAY>.json).
  precheck.py quiet   -> records a quiet run: last_weekly_run in watchlist.json + one line in logs/history.md.
  precheck.py brief   -> prints a compact brief for the coordinator prompt.
  precheck.py route   -> logs/route_<TODAY>.json (daily mode): every stock skip/auto/helper/opus; prints OPUS or NO_OPUS.
"""
import datetime as dt, json, os, re, subprocess, sys, time, urllib.request

JOB = os.path.dirname(os.path.abspath(__file__))
TODAY = os.environ.get("VAL_TODAY", dt.date.today().isoformat())
WL = os.path.join(JOB, "watchlist.json")
PRE = os.path.join(JOB, "logs", f"precheck_{TODAY}.json")
SCREEN = os.path.join(JOB, "logs", f"screen_{TODAY}.json")
ROUTE = os.path.join(JOB, "logs", f"route_{TODAY}.json")
JUDGED_DAYS = 3  # a news_judged entry covers screener dates within +/- 3 days
PRICE_MOVE = 0.15
FX_MOVE = 0.01  # rebuild a converted stock when its exchange rate moved more than this since the model's rate
SO_MAX, SO_DAYS = 2, 90

# 8-K items that change the thesis on their own; other 8-K items and 6-Ks go to the screener to judge.
HARD_8K = {"1.01", "1.02", "1.03", "2.01", "2.02", "2.03", "2.05", "2.06", "3.01", "3.02", "4.02"}
RESULT_FORMS = {"10-Q", "10-K", "20-F", "40-F", "10-Q/A", "10-K/A", "20-F/A"}
HARD_PREFIX = ("424B", "S-1", "F-1", "SC TO", "DEFM14", "PREM14", "SC 14D9", "25-NSE")
SOFT_FORMS = {"6-K", "8-K", "8-K/A", "S-3", "F-3", "S-3ASR", "F-3ASR"}


def load():
    return json.load(open(WL))


def get(url, ua):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def first_monday(d):
    return d.weekday() == 0 and d.day <= 7


def filled_closes(res):
    """Daily closes; if Yahoo left the newest bar null, use the quote's price when it is from that same day."""
    closes, ts, m = list(res["indicators"]["quote"][0]["close"]), res["timestamp"], res.get("meta", {})
    px, t, off = m.get("regularMarketPrice"), m.get("regularMarketTime"), m.get("gmtoffset", 0)
    if closes and closes[-1] is None and px and t and (t + off) // 86400 == (ts[-1] + off) // 86400:
        closes[-1] = px
    return closes


def yahoo_close(sym):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d"
    d = get(url, "Mozilla/5.0")["chart"]["result"][0]
    closes = [c for c in filled_closes(d) if c is not None]
    return closes[-1]


def model_fx(ticker):
    """The exchange rate the model was last built with (a good Python rebuild writes it into the cfg)."""
    with open(os.path.join(JOB, "builders", f"cfg_{ticker.lower()}.py")) as f:
        return float(re.search(r'auto\("' + ticker + r'", "fx", ([0-9.]+), __file__\)', f.read())[1])


def edgar(cik, since, ua):
    r = get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", ua)["filings"]["recent"]
    hard, soft = [], []
    for i, fdate in enumerate(r["filingDate"]):
        if fdate <= since:
            break  # newest first
        form, items = r["form"][i], r["items"][i]
        acc = r["accessionNumber"][i].replace("-", "")
        rec = {"date": fdate, "form": form, "items": items, "desc": r["primaryDocDescription"][i],
               "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{r['primaryDocument'][i]}"}
        its = set(filter(None, items.split(",")))
        if form in RESULT_FORMS or form.startswith(HARD_PREFIX) or (form.startswith("8-K") and its & HARD_8K):
            hard.append(rec)
        elif form in SOFT_FORMS:
            soft.append(rec)
    return hard, soft


def check():
    w = load()
    today = dt.date.fromisoformat(TODAY)
    last_full = w.get("last_full_refresh")
    full = first_monday(today) or not last_full or (today - dt.date.fromisoformat(last_full)).days > 35
    ua = f"valuation-job/1.0 {w['owner_email']}"  # SEC fair-access policy requires a contact address; it is sent to sec.gov only
    out = {"date": TODAY, "mode": "full" if full else "targeted", "errors": [], "stocks": {}}
    try:
        ciks = {} if not any(s.get("edgar", True) for s in w["stocks"]) else {v["ticker"]: v["cik_str"] for v in get("https://www.sec.gov/files/company_tickers.json", ua).values()}
    except Exception as e:
        ciks = {}; out["errors"].append(f"EDGAR ticker map: {e}")
    for s in w["stocks"]:
        t = s["ticker"]; rec = {"name": s["name"], "model_date": s["model_date"], "next_report_hint": s.get("next_report_hint"),
                                  "standalone": bool(s.get("standalone")), "screen_skip": bool(s.get("screen_skip"))}
        try:
            px = yahoo_close(s["yahoo"]); mv = px / s["price_at_model"] - 1
            rec.update(price=round(px, 4), price_at_model=s["price_at_model"], move_pct=round(mv, 4), price_flag=abs(mv) > s.get("price_move", PRICE_MOVE))  # per-stock override
        except Exception as e:
            rec["price_flag"] = None; out["errors"].append(f"{t} price: {e}")
        pair = (s.get("extra_inputs") or {}).get("fx")
        if pair:
            try:
                now, then = yahoo_close(pair), model_fx(t)
                rec.update(fx=round(now, 6), fx_at_model=then, fx_move_pct=round(now / then - 1, 4), fx_flag=abs(now / then - 1) > FX_MOVE)
            except Exception as e:  # not in "errors": that would wake Opus. The email reports it.
                rec["fx_error"] = f"{type(e).__name__}: {e}"
        if t in ciks and s.get("edgar", True):  # "edgar": false skips the SEC lookup (e.g. a foreign ticker that a US company also uses)
            try:
                rec["edgar_hard"], rec["edgar_soft"] = edgar(ciks[t], s["model_date"], ua)
            except Exception as e:
                out["errors"].append(f"{t} EDGAR: {e}")
            time.sleep(0.2)  # stay far below SEC's 10 requests/second
        out["stocks"][t] = rec
    due = [s for s in w["stocks"] if not s.get("second_opinion_skip") and
           (not s.get("second_opinion", {}).get("date") or
            (today - dt.date.fromisoformat(s["second_opinion"]["date"])).days > SO_DAYS)]
    due.sort(key=lambda s: s.get("second_opinion", {}).get("date") or "")  # missing first, then oldest; stable = watchlist order
    out["second_opinion_due"] = [s["ticker"] for s in due[:SO_MAX]]
    json.dump(out, open(PRE, "w"), indent=2)
    print(f"precheck {TODAY}: mode={out['mode']} price_flags={[t for t, r in out['stocks'].items() if r.get('price_flag')]} "
          f"edgar_hard={[t for t, r in out['stocks'].items() if r.get('edgar_hard')]} "
          f"edgar_soft={[t for t, r in out['stocks'].items() if r.get('edgar_soft')]} "
          f"second_opinion_due={out['second_opinion_due']} errors={len(out['errors'])}")


def reasons():
    """Why the coordinator must run; empty list means a quiet run."""
    p = json.load(open(PRE)); why = []
    if p["mode"] == "full": why.append("full refresh")
    if os.environ.get("FORCE_TICKERS"): why.append(f"forced: {os.environ['FORCE_TICKERS']}")
    if p["errors"]: why.append(f"precheck errors: {len(p['errors'])}")  # fail safe: a blind spot wakes Opus
    for t, r in p["stocks"].items():
        if r.get("price_flag") is None: continue
        if r["price_flag"]: why.append(f"{t} price {r['move_pct']:+.1%}")
        if r.get("edgar_hard"): why.append(f"{t} SEC " + ", ".join(f"{f['form']} {f['date']}" for f in r["edgar_hard"]))
    if p["second_opinion_due"]: why.append("second opinion due: " + ", ".join(p["second_opinion_due"]))
    if p["mode"] != "full":
        try:
            sc = json.load(open(SCREEN))
            for f in sc["stocks"]:
                if f.get("flag") in ("possible", "likely"): why.append(f"{f['ticker']} news ({f['flag']}): {f.get('event', '')}")
        except Exception as e:
            why.append(f"screener missing/unreadable: {e}")
    return why


def filing_judged(t, f):
    """A hard SEC filing Opus already judged not material: a news_judged entry with the same date naming the form."""
    try:
        st = [x for x in load()["stocks"] if x["ticker"] == t][0]
    except Exception:
        return False
    return any(j.get("date") == f.get("date") and f.get("form") and f["form"] in (j.get("event") or "")
               and (j.get("verdict") or "").startswith("not material") for j in st.get("news_judged", []))


def route():
    """Daily mode: sort each stock. opus reasons > price move (helper if the stock is "standalone", else auto) > skip.
    A due second opinion never wakes Opus by itself; at most one (the first due) runs per day."""
    p = json.load(open(PRE)); full = p["mode"] == "full"
    stocks = list(p["stocks"])
    force = {t.strip() for t in os.environ.get("FORCE_TICKERS", "").replace(",", " ").split() if t.strip()}
    why = {t: [] for t in stocks}
    for e in p["errors"]:
        t = e.split(" ", 1)[0]
        for u in ([t] if t in why else stocks):  # an error not tied to one stock is a blind spot for all of them
            why[u].append(f"precheck error: {e}")
    for t, r in p["stocks"].items():
        if full: why[t].append("full refresh")
        if t in force: why[t].append("forced")
        if r.get("price_flag") is None: why[t].append("price unavailable")
        hard = [f for f in r.get("edgar_hard") or [] if full or not filing_judged(t, f)]
        if hard: why[t].append("SEC " + ", ".join(f"{f['form']} {f['date']}" for f in hard))
    if not full:
        try:
            judged = {x["ticker"]: [j.get("date") for j in x.get("news_judged", []) if j.get("date")] for x in load()["stocks"]}
        except Exception:
            judged = {}
        try:
            for f in json.load(open(SCREEN))["stocks"]:
                t, d = f["ticker"], (f.get("date") or "").strip()
                if f.get("flag") not in ("possible", "likely") or t not in why:
                    continue
                if d and d <= (p["stocks"][t].get("model_date") or ""):
                    continue  # event on/before the model date is already in the model (SCREENER.md: events AFTER it)
                if d and any(abs((dt.date.fromisoformat(d) - dt.date.fromisoformat(j)).days) <= JUDGED_DAYS for j in judged.get(t, [])):
                    continue  # Opus already judged this event not material (watchlist news_judged; screener dates drift by a day or two)
                why[t].append(f"news ({f['flag']}): {f.get('event', '')}")
        except Exception as e:
            for t in stocks:
                if not p["stocks"][t].get("screen_skip"): why[t].append(f"screener missing/unreadable: {e}")
    out = {"date": TODAY, "mode": p["mode"], "tickers": {}, "second_opinion": (p.get("second_opinion_due") or [None])[0]}
    for t, r in p["stocks"].items():
        if why[t]:
            out["tickers"][t] = {"route": "opus", "why": why[t]}
        elif r.get("price_flag"):
            out["tickers"][t] = {"route": "helper" if r.get("standalone") else "auto", "why": [f"price {r['move_pct']:+.1%}"]}
        elif r.get("fx_flag"):
            out["tickers"][t] = {"route": "auto", "why": [f"exchange rate {r['fx_move_pct']:+.1%}"]}
        else:
            out["tickers"][t] = {"route": "skip", "why": []}
    out["opus"] = [t for t, v in out["tickers"].items() if v["route"] == "opus"]
    tmp = ROUTE + ".tmp"; json.dump(out, open(tmp, "w"), indent=2); os.replace(tmp, ROUTE)
    return out


def decide():
    why = reasons()
    print("WAKE" if why else "QUIET")
    for r in why: print(" -", r, file=sys.stderr)


def quiet():
    w = load(); w["last_weekly_run"] = TODAY
    tmp = WL + ".tmp"; json.dump(w, open(tmp, "w"), indent=2, ensure_ascii=False); open(tmp, "a").write("\n"); os.replace(tmp, WL)
    with open(os.path.join(JOB, "logs", "history.md"), "a") as h:
        h.write(f"\n## {TODAY}: quiet run (precheck)\n- No price move >15%, no material SEC filing, no flagged news, no second opinion due. Opus not started.\n")
    print("quiet run recorded")


def brief():
    p = json.load(open(PRE))
    try: sc = json.load(open(SCREEN))
    except Exception: sc = None
    print(f"## Precheck brief for {TODAY} (already gathered; do not re-fetch it)")
    print(f"Mode: {p['mode']}. Second opinions due (Step 1b, before thesis-event additions): {p['second_opinion_due'] or 'none'}.")
    print("Why you were started: " + "; ".join(reasons()))
    if p["errors"]: print("Precheck errors (check these stocks yourself): " + "; ".join(p["errors"]))
    print("\nPer stock: price vs price_at_model, SEC filings since model_date (hard = results/material/offering; soft = for judgement):")
    for t, r in p["stocks"].items():
        mv = f"{r['move_pct']:+.1%}" if r.get("move_pct") is not None else "n/a"
        line = f"- {t}: {r.get('price', 'n/a')} vs {r.get('price_at_model', 'n/a')} ({mv})"
        for k in ("edgar_hard", "edgar_soft"):
            if r.get(k): line += f"; {k}: " + ", ".join(f"{f['form']} {f['items']} {f['date']} {f['url']}" for f in r[k])
        print(line)
    if sc:
        print("\nNews screen (Sonnet, web search):")
        for f in sc["stocks"]:
            print(f"- {f['ticker']}: {f.get('flag')} {f.get('event', '')} {f.get('date', '')} {f.get('source', '')}")


def screen_input():
    """Stock list appended to SCREENER.md ("screen_skip" stocks are left out)."""
    p = json.load(open(PRE))
    for t, r in p["stocks"].items():
        if r.get("screen_skip"): continue
        line = f"- {t} ({r['name']}): model date {r['model_date']}; next_report_hint: {r.get('next_report_hint') or 'n/a'}"
        if r.get("edgar_soft"):
            line += "; SEC filings to judge: " + ", ".join(f"{f['form']} {f['items']} {f['date']} {f['url']}" for f in r["edgar_soft"])
        print(line)


def screen_save():
    """Parse the screener's reply (stdin) into logs/screen_<TODAY>.json; on failure write nothing (decide() then wakes Opus)."""
    txt = sys.stdin.read()
    try:
        d = json.loads(txt[txt.index("{"):txt.rindex("}") + 1])
        assert isinstance(d["stocks"], list) and all("ticker" in s and "flag" in s for s in d["stocks"])
    except Exception as e:
        print(f"screener output unusable: {e}"); sys.exit(1)
    json.dump(d, open(SCREEN, "w"), indent=2)
    print("screen: " + ", ".join(f"{s['ticker']}={s['flag']}" for s in d["stocks"]))


if __name__ == "__main__":
    {"check": check, "decide": decide, "quiet": quiet, "brief": brief, "route": lambda: print("OPUS" if route()["opus"] else "NO_OPUS"),
     "screen-input": screen_input, "screen-save": screen_save}[sys.argv[1]]()
