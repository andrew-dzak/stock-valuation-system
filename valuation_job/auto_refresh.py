#!/usr/bin/env python3
"""Daily Python refresh (no Claude) for stocks that only need new market inputs.

  auto_refresh.py run                          -> refresh every "auto" ticker in logs/route_<TODAY>.json:
                                                  fetch Yahoo closes (+ each stock's extra_inputs) and the 10Y UST,
                                                  write builders/auto_inputs.json, move RF_USD if >10bp, rebuild with
                                                  run_all.py and check the HELPER.md quality gates.
                                                  Writes logs/auto_<TODAY>.json = {"date","rf_changed","rf_note","results":[...]}.
  auto_refresh.py apply-helper <file> [--ticker T]
                                               -> validate a Sonnet helper's HELPER.md reply and append it to the same results.

It never writes watchlist.json (apply_results.py does) and never changes Bear/Base/Bull assumptions.
"""
import contextlib, datetime as dt, fcntl, glob, json, os, re, shutil, subprocess, sys

sys.path.insert(0, os.path.join(os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__))), "builders"))
from auto_inputs import bake, extra, fetch_market, write_entries  # noqa: E402

RF_BP = 0.0010  # move RF_USD only when the 10Y UST moved more than 10bp (JOB.md rule)


def vj():
    return os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__)))


def today():
    return os.environ.get("VAL_TODAY", dt.date.today().isoformat())


def root():
    return os.path.dirname(vj())


def _wl():
    return json.load(open(os.path.join(vj(), "watchlist.json")))


def _auto_path():
    return os.path.join(vj(), "logs", f"auto_{today()}.json")


@contextlib.contextmanager
def _locked():
    """Parallel helpers append to the same auto_<TODAY>.json: serialise the read-modify-write."""
    with open(_auto_path() + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        yield


def _save(out):
    p = _auto_path(); tmp = f"{p}.{os.getpid()}.tmp"
    json.dump(out, open(tmp, "w"), indent=2, ensure_ascii=False); open(tmp, "a").write("\n"); os.replace(tmp, p)


def update_rf(ust10y, date):
    """Rewrite RF_USD / RF_USD_NOTE in builders/market_inputs.py when |change| > 10bp. Returns True if changed."""
    p = os.path.join(vj(), "builders", "market_inputs.py"); s = open(p).read()
    old = float(re.search(r"(?m)^RF_USD = ([0-9.]+)", s).group(1))
    if ust10y is None or abs(ust10y - old) <= RF_BP + 1e-12:
        return False
    bak = f"{p}.bak_{today()}"
    if not os.path.exists(bak):
        shutil.copy2(p, bak)
    bp = round((ust10y - old) * 10000)
    note = (f"Source: 10Y UST {ust10y * 100:.2f}% par yield {date} (home.treasury.gov daily treasury par yield curve, accessed {today()}). "
            f"Was {old * 100:.2f}%; moved {bp:+d}bp (>10bp rule), updated by daily job {today()}.")
    s = re.sub(r"(?m)^RF_USD = [0-9.]+", f"RF_USD = {round(ust10y, 6)}", s, count=1)
    s, n = re.subn(r'(?s)RF_USD_NOTE = \(.*?"\)\n', lambda m: f"RF_USD_NOTE = ({json.dumps(note)})\n", s, count=1)
    assert n == 1, "RF_USD_NOTE block not found"
    tmp = p + ".tmp"; open(tmp, "w").write(s); os.replace(tmp, p)
    return True


def _backup_same_day(folder, ticker):
    stamp = dt.datetime.now().strftime("%H%M")
    for f in glob.glob(os.path.join(root(), folder, f"{ticker}_*_{today()}.*")):
        base, ext = os.path.splitext(f)
        shutil.copy2(f, f"{base}_prerun{stamp}{ext}")


CASE_RE = re.compile(r"^\s+(\S+) (Bear|Base|Bull): today \$(-?[0-9.]+)", re.M)


def gates(out):
    """HELPER.md quality gates on run_all.py output. Returns (values dict or None, reason)."""
    rec = re.findall(r"^(\S+\.xlsx) (\S+) (\S+)", out, re.M)
    if len(rec) < 2 or any(st != "success" or n not in ("0", "None") for _, st, n in rec):
        return None, f"recalc not clean: {rec}"
    v = {k.lower(): float(x) for _, k, x in CASE_RE.findall(out)}
    if set(v) != {"bear", "base", "bull"}:
        return None, f"cases missing: got {sorted(v)}"
    if min(v.values()) < 0:
        return None, f"negative value: {v}"
    if not v["bear"] <= v["base"] <= v["bull"]:
        return None, f"Bear > Base or Base > Bull: {v}"
    m = re.search(r"sensitivity centers: \[([^\]]*)\]", out)
    cs = [float(x) for x in m.group(1).split(",")] if m and m.group(1).strip() else []
    if not cs or any(abs(c - v["base"]) > 0.011 for c in cs):
        return None, f"sensitivity centres != Base {v['base']}: {cs}"
    return v, ""


def refresh(ticker, price=None, inputs=None):
    s = next(x for x in _wl()["stocks"] if x["ticker"] == ticker)
    r = {"ticker": ticker, "status": "FAILED", "reason": "", "bear": None, "base": None, "bull": None,
         "price": price, "model_date": today(), "model_files": [], "inputs": inputs or {}, "source": "auto"}
    _backup_same_day(s["folder"], ticker)
    env = dict(os.environ, VAL_DATE=today(), VJ_DIR=vj())
    try:
        p = subprocess.run([sys.executable, "run_all.py", ticker], cwd=os.path.join(vj(), "builders"), env=env,
                           capture_output=True, text=True, timeout=900)
    except Exception as e:
        r["reason"] = f"build error: {e}"; return r
    if p.returncode:
        r["reason"] = f"run_all.py exit {p.returncode}: {(p.stderr or '')[-300:]}"; return r
    v, why = gates(p.stdout)
    if v is None:
        r["reason"] = why; return r
    r.update(status="OK", **{k: round(x, 4) for k, x in v.items()})
    r["baked"] = bake(ticker)  # today's market inputs become the cfg defaults
    try:
        import importlib
        from diagnostics import analyze_cfg
        cfg = importlib.import_module(f"cfg_{ticker.lower()}").CFG
        r["diagnostics"] = analyze_cfg(cfg)
    except Exception as e:  # sync_diagnostics.py retries later in the run and reports it if it still fails
        r["diagnostics_error"] = f"{type(e).__name__}: {e}"
    r["model_files"] = [os.path.join(root(), s["folder"], f"{ticker}_DCF_Model_{today()}.xlsx"),
                        os.path.join(root(), s["folder"], f"{ticker}_Comps_{today()}.xlsx")]
    return r


def run():
    route = json.load(open(os.path.join(vj(), "logs", f"route_{today()}.json")))
    autos = [t for t, x in route["tickers"].items() if x["route"] == "auto"]
    out = {"date": today(), "rf_changed": False, "rf_note": "", "results": []}
    if not autos:
        _save(out); return out
    m = fetch_market(autos)
    write_entries(m, autos)
    if m.get("ust10y") is not None:
        out["rf_changed"] = update_rf(m["ust10y"], m["ust10y_date"])
        out["rf_note"] = f"10Y UST {m['ust10y'] * 100:.2f}% ({m['ust10y_date']})" + (" -> RF_USD updated" if out["rf_changed"] else " (within 10bp, RF_USD unchanged)")
    else:
        out["rf_note"] = "10Y UST unavailable; RF_USD unchanged"
    for t in autos:
        if t not in m["closes"]:  # no fresh close -> never rebuild on a stale price
            out["results"].append({"ticker": t, "status": "FAILED", "source": "auto", "model_date": today(),
                                   "reason": "price unavailable: " + "; ".join(e for e in m["errors"] if e.startswith(t)),
                                   "bear": None, "base": None, "bull": None, "price": None, "model_files": []})
            continue
        inputs = {k: v for k, v in m["closes"].items() if t in extra().get(k, {})}
        out["results"].append(refresh(t, price=m["closes"][t], inputs={"close_date": m["close_dates"][t], **inputs}))
        _save(out)  # keep partial progress if a later build hangs
    _save(out)
    return out


def apply_helper(path, ticker=None):
    txt = open(path).read()
    try:
        d = json.loads(txt[txt.index("{"):txt.rindex("}") + 1])
        ticker = d.get("ticker") or ticker
    except Exception as e:
        d = {"ticker": ticker, "status": "FAILED", "reason_if_failed": f"helper reply unparseable: {e}"}
    r = {"ticker": ticker, "source": "helper", "model_date": today(), "status": "FAILED", "reason": "",
         "bear": d.get("bear"), "base": d.get("base"), "bull": d.get("bull"), "price": d.get("price"),
         "model_files": d.get("model_files") or []}
    for k in ("input_changes", "proposed_assumption_changes", "concerns", "new_results_or_guidance"):
        if k in d: r[k] = d[k]
    try:
        b, m_, u = (float(d[k]) for k in ("bear", "base", "bull"))
        ok_nums = True
    except Exception:
        ok_nums = False
    try:
        ok_px = float(d.get("price")) > 0
    except Exception:
        ok_px = False
    if d.get("status") != "OK":
        r["reason"] = d.get("reason_if_failed") or "helper reported FAILED"
    elif not ok_nums:
        r["reason"] = "helper reply missing bear/base/bull numbers"
    elif not ok_px:
        r["reason"] = f"helper reply has no valid price: {d.get('price')!r}"
    elif min(b, m_, u) < 0:
        r["reason"] = f"negative value: {b}/{m_}/{u}"
    elif not b <= m_ <= u:
        r["reason"] = f"Bear > Base or Base > Bull: {b}/{m_}/{u}"
    else:
        r.update(status="OK", bear=b, base=m_, bull=u, price=float(d["price"]))
    with _locked():
        try:
            out = json.load(open(_auto_path()))
        except (FileNotFoundError, ValueError):
            out = {"date": today(), "rf_changed": False, "rf_note": "", "results": []}
        out["results"] = [x for x in out["results"] if x.get("ticker") != ticker] + [r]
        _save(out)
    print(f"helper {ticker}: {r['status']} {r['reason']}")
    return r


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "run":
        o = run()
        print("auto refresh: " + (", ".join(f"{r['ticker']}={r['status']}" for r in o["results"]) or "nothing to do") + f"; {o['rf_note']}")
    elif cmd == "apply-helper":
        a = sys.argv[2:]
        apply_helper(a[0], a[a.index("--ticker") + 1] if "--ticker" in a else None)
    else:
        sys.exit(f"unknown command {cmd}")
