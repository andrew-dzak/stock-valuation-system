"""Market inputs for the daily Python refresh (no Claude).

cfg files call auto(ticker, key, default, __file__): the value in builders/auto_inputs.json wins only when that
entry was written AFTER the cfg file was last edited, so a hand/Opus/helper edit always beats a stale auto value.
A stock can name more daily quotes in watchlist.json, e.g. "extra_inputs": {"fx": "EURUSD=X"}: the cfg then reads them
with auto("<TICKER>", "fx", <number>, __file__).
Python only ever changes prices, rf and those extra quotes here, never Bear/Base/Bull assumptions.
"""
import csv, datetime as dt, io, json, os, re, shutil, urllib.request

TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
            "{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")


STALE_DAYS = 4  # a close older than this (calendar days) counts as unavailable (halt, holiday run, API glitch)


def _today():
    return os.environ.get("VAL_TODAY", dt.date.today().isoformat())


def _vj():
    return os.environ.get("VJ_DIR", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _path():
    return os.path.join(_vj(), "builders", "auto_inputs.json")


def _load():
    try:
        return json.load(open(_path()))
    except (FileNotFoundError, ValueError):
        return {}


def _live(entry, cfg_file):
    try:
        return dt.datetime.fromisoformat(entry["written_at"]).timestamp() > os.path.getmtime(cfg_file)
    except (KeyError, ValueError, OSError):
        return False


def auto(ticker, key, default, cfg_file):
    e = _load().get(ticker)
    return e[key] if e and key in e and _live(e, cfg_file) else default


def auto_note(ticker):
    e = _load().get(ticker)
    cfg = os.path.join(_vj(), "builders", f"cfg_{ticker.lower()}.py")
    return e.get("note", "") if e and _live(e, cfg) else ""


def _get_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def filled_closes(res):
    """Daily closes; if Yahoo left the newest bar null, use the quote's price when it is from that same day."""
    closes, ts, m = list(res["indicators"]["quote"][0]["close"]), res["timestamp"], res.get("meta", {})
    px, t, off = m.get("regularMarketPrice"), m.get("regularMarketTime"), m.get("gmtoffset", 0)
    if closes and closes[-1] is None and px and t and (t + off) // 86400 == (ts[-1] + off) // 86400:
        closes[-1] = px
    return closes


def yahoo_last(sym):
    """(close, exchange-local date) of the newest non-empty daily close."""
    d = json.loads(_get_text(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d"))["chart"]["result"][0]
    off = d.get("meta", {}).get("gmtoffset", 0)
    pts = [(c, t) for c, t in zip(filled_closes(d), d["timestamp"]) if c is not None]
    c, t = pts[-1]
    return float(c), dt.datetime.fromtimestamp(t + off, dt.timezone.utc).date().isoformat()


def parse_treasury_csv(text):
    """Newest 10Y par yield as a decimal, and its date."""
    rows = [r for r in csv.DictReader(io.StringIO(text)) if (r.get("10 Yr") or "").strip()]
    r = max(rows, key=lambda r: dt.datetime.strptime(r["Date"], "%m/%d/%Y"))
    return round(float(r["10 Yr"]) / 100, 6), dt.datetime.strptime(r["Date"], "%m/%d/%Y").date().isoformat()


def extra():
    """{Yahoo symbol: {ticker: key}} from every stock's extra_inputs in watchlist.json."""
    try:
        stocks = json.load(open(os.path.join(_vj(), "watchlist.json")))["stocks"]
    except (FileNotFoundError, ValueError, KeyError):
        return {}
    out = {}
    for s in stocks:
        for key, sym in (s.get("extra_inputs") or {}).items():
            out.setdefault(sym, {})[s["ticker"]] = key
    return out


def fetch_market(tickers):
    w = json.load(open(os.path.join(_vj(), "watchlist.json")))
    sym = {s["ticker"]: s["yahoo"] for s in w["stocks"]}
    out = {"closes": {}, "close_dates": {}, "ust10y": None, "ust10y_date": None, "errors": []}
    want = [(t, sym[t]) for t in tickers if t in sym] + [(x, x) for x, users in extra().items() if set(users) & set(tickers)]
    for key, s in want:
        try:
            c, d = yahoo_last(s)
            if (dt.date.fromisoformat(_today()) - dt.date.fromisoformat(d)).days > STALE_DAYS:
                raise ValueError(f"stale close {c} from {d}")
            out["closes"][key], out["close_dates"][key] = c, d
        except Exception as e:
            out["errors"].append(f"{key} close: {e}")
    y = dt.date.today().year
    for yr in (y, y - 1):  # early January: the new year's file can be empty
        try:
            out["ust10y"], out["ust10y_date"] = parse_treasury_csv(_get_text(TREASURY.format(y=yr)))
            break
        except Exception as e:
            out["errors"].append(f"UST10Y {yr}: {e}")
    return out


def write_entries(market, tickers):
    """Write/replace builders/auto_inputs.json entries for tickers that have a fresh close; keep the others."""
    c, d = market["closes"], market["close_dates"]
    data = _load(); stamp = dt.datetime.now().isoformat(); today = _today()
    for t in tickers:
        if t not in c:
            continue
        e = {"price": round(c[t], 4), "price_date": d[t], "written_at": stamp}
        note = f"AUTO-REFRESH {today}: price ${c[t]:,.2f} (Yahoo close {d[t]})"
        for x, users in extra().items():
            if t in users and x in c:
                k = users[t]
                e[k], e[k + "_date"] = round(c[x], 6 if k == "fx" else 4), d[x]
                note += f"; {k} {x} {c[x]:,.4f} ({d[x]})"
        e["note"] = note + ". "
        data[t] = e
    p = _path(); tmp = p + ".tmp"
    json.dump(data, open(tmp, "w"), indent=2, ensure_ascii=False); open(tmp, "a").write("\n"); os.replace(tmp, p)


def bake(ticker):
    """After a GOOD auto build: write the live override values into the cfg's auto(...) defaults, so a later hand,
    helper or Opus edit of the cfg (which makes the override stale) keeps today's market inputs. Price and extra quotes
    only, exactly the values the build used. Returns the number of literals replaced."""
    cfg = os.path.join(_vj(), "builders", f"cfg_{ticker.lower()}.py")
    e = _load().get(ticker)
    if not e or not os.path.exists(cfg) or not _live(e, cfg):
        return 0
    s = open(cfg).read(); n = 0
    pat = re.compile(r'auto\("' + re.escape(ticker) + r'", "(\w+)", ("[^"]*"|[-0-9.eE]+), __file__\)')

    def sub(m):
        nonlocal n
        k = m.group(1)
        if k not in e or k in ("written_at", "note"):
            return m.group(0)
        n += 1
        v = e[k]
        return f'auto("{ticker}", "{k}", {json.dumps(v) if isinstance(v, str) else repr(v)}, __file__)'
    s2 = pat.sub(sub, s)
    if n and s2 != s:
        bak = f"{cfg}.bak_{_today()}"
        if not os.path.exists(bak):
            shutil.copy2(cfg, bak)
        tmp = cfg + ".tmp"; open(tmp, "w").write(s2); os.replace(tmp, cfg)
    return n
