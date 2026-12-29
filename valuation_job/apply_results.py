#!/usr/bin/env python3
"""Apply the day's refresh results to watchlist.json and plan/finish alert moves.

  python3 -I apply_results.py run                   # after auto_refresh / helpers
  python3 -I apply_results.py finish-alerts <reply> # after move_alerts.sh
"""
import json, math, os, sys
from datetime import date

ALERT_CHANGE = 0.02


def vj():
    return os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__)))


def today():
    return os.environ.get("VAL_TODAY", date.today().isoformat())


def root():
    return os.path.dirname(vj().rstrip("/"))


def _decimals(step):
    s = f"{step:.10f}".rstrip("0")
    return len(s.split(".")[1]) if "." in s else 0


def _round(x, step, mode):
    q = x / step
    q = math.floor(q + 1e-9) if mode == "down" else math.floor(q + 0.5 + 1e-9)
    return round(q * step, _decimals(step))


def regime_multiplier(wl):
    reg = (wl or {}).get("regime") or {}
    m = reg.get("trigger_multiplier", 1.0)
    return float(m) if m is not None else 1.0


def new_trigger(stock, bear, base, bull, regime_mult=1.0):
    c = stock["trigger_calc"]
    k = c["kind"]
    if k == "owner_fixed":
        return None
    if k == "mult":
        raw = c["k"] * {"bear": bear, "base": base, "bull": bull}[c["of"]]
    elif k == "prob":
        w = c["w"]
        raw = w[0] * bear + w[1] * base + w[2] * bull
    elif k == "mid_fixed":
        raw = (bear + c["fixed"]) / 2
    else:
        raise ValueError(f"unknown trigger_calc kind {k!r}")
    raw = raw * float(regime_mult)
    if c.get("floor") == "bear":  # these alerts never sit below the Bear value
        raw = max(raw, bear)
    return _round(raw, c["step"], c["mode"])


def _load(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def _wl_path():
    return os.path.join(vj(), "watchlist.json")


def _rel(p):
    if not p:
        return p
    r = root()
    ap = os.path.abspath(p if os.path.isabs(p) else os.path.join(r, p))
    if ap.startswith(r + os.sep):
        return os.path.relpath(ap, r)
    return p


def _fmt(x):
    return "n/a" if x is None else f"{x:g}" if isinstance(x, (int, float)) else str(x)


def run():
    T = today()
    logs = os.path.join(vj(), "logs")
    os.makedirs(logs, exist_ok=True)
    wl = _load(_wl_path())
    rmult = regime_multiplier(wl)
    epoch = (wl.get("regime") or {}).get("epoch_date")
    auto = _load(os.path.join(logs, f"auto_{T}.json"), {}) or {}
    results = auto.get("results") or []
    by = {s["ticker"]: s for s in wl["stocks"]}
    moves, lines, failed, hist_rows = [], [], [], []
    seen = set()
    for s in wl["stocks"]:
        if s.get("alert_paused"):  # routine is disabled at the owner's request: nothing to move or retry
            s.pop("pending_trigger", None)
            s.pop("pending_trigger_note", None)

    def add_move(s, retry, model_file=None):
        new = new_trigger(s, s["bear"], s["base"], s["bull"], regime_mult=rmult)
        if new is None:
            return None
        old = s.get("current_trigger")
        moves.append({"ticker": s["ticker"], "alert_id": s.get("alert_id"), "old": old, "new": new,
                      "rule": s.get("trigger_rule"), "at_or_above_price": bool(new >= s["price_at_model"]),
                      "bear": s["bear"], "base": s["base"], "bull": s["bull"],
                      "model_file": model_file or s.get("model_file"), "price": s["price_at_model"],
                      "model_date": s.get("model_date"), "retry_pending": retry})
        return new

    for r in results:
        s = by.get(r.get("ticker"))
        if s is None:
            continue
        if r.get("status") != "OK":
            failed.append(r)
            continue
        old_base = s.get("base")
        s["model_date"] = r["model_date"]
        s["price_at_model"] = r["price"]
        s["bear"], s["base"], s["bull"] = r["bear"], r["base"], r["bull"]
        if r.get("diagnostics"):
            s["diagnostics"] = dict(s.get("diagnostics") or {}, **r["diagnostics"])
        files = r.get("model_files") or []
        if files:
            s["model_file"] = _rel(files[0])
        seen.add(s["ticker"])
        hist_rows.append({"date": T, "ticker": s["ticker"], "bear": s["bear"], "base": s["base"],
                          "bull": s["bull"], "price": s["price_at_model"],
                          "regime_mult": rmult, "epoch": epoch,
                          "method": (r.get("diagnostics") or {}).get("method")})
        new = new_trigger(s, s["bear"], s["base"], s["bull"], regime_mult=rmult)
        cur = s.get("current_trigger")
        pending = s.get("pending_trigger") is not None
        move = False
        if new is not None and not s.get("alert_paused"):
            if pending:
                move = True
            elif cur and abs(new / cur - 1) > ALERT_CHANGE:
                move = True
            elif not cur:
                move = True
        if move:
            add_move(s, pending)
        lines.append(f"- {s['ticker']}: Base {_fmt(old_base)} -> {_fmt(s['base'])}; trigger {_fmt(cur)} -> "
                     f"{_fmt(new) if new is not None else 'owner-fixed (not moved)'}"
                     f"{' (planned move)' if move else ' (alert paused, not moved)' if s.get('alert_paused') else ''}; status OK; source {r.get('source', '?')}")
    # old pending triggers of stocks not refreshed today
    for s in wl["stocks"]:
        if s["ticker"] not in seen and s.get("pending_trigger") is not None:
            if add_move(s, True) is not None:
                lines.append(f"- {s['ticker']}: not refreshed; retrying pending trigger -> {_fmt(moves[-1]['new'])}")
    if results or auto:
        wl["last_weekly_run"] = T
    _write_json(_wl_path(), wl)
    _write_json(os.path.join(logs, f"alert_moves_{T}.json"), moves)
    if hist_rows:
        with open(os.path.join(logs, "valuation_history.jsonl"), "a") as hf:
            for row in hist_rows:
                hf.write(json.dumps(row, ensure_ascii=False) + "\n")

    sec = [f"\n## {T} (daily Python refresh)"]
    sec += lines or ["- No stocks refreshed by Python today."]
    for r in failed:
        sec.append(f"- {r.get('ticker')}: FAILED ({r.get('reason')}); watchlist untouched; source {r.get('source', '?')}")
    sec.append(f"- Planned alert moves: {len(moves)}")
    with open(os.path.join(logs, "history.md"), "a") as f:
        f.write("\n".join(sec) + "\n")
    return moves


def finish_alerts(reply_path):
    T = today()
    logs = os.path.join(vj(), "logs")
    moves = _load(os.path.join(logs, f"alert_moves_{T}.json"), []) or []
    reply = _load(reply_path)
    nr = not isinstance(reply, list)
    rmap = {}
    if not nr:
        for x in reply:
            if isinstance(x, dict) and x.get("ticker"):
                rmap[x["ticker"]] = x
    wl = _load(_wl_path())
    by = {s["ticker"]: s for s in wl["stocks"]}
    out = []
    for m in moves:
        x = rmap.get(m["ticker"])
        if nr:
            status, detail = "REFUSED", "no reply"
        elif x is None:
            status, detail = "FAILED", "no reply for this ticker"
        else:
            status = x.get("status") if x.get("status") in ("MOVED", "REFUSED", "FAILED") else "FAILED"
            detail = str(x.get("detail", ""))
        s = by.get(m["ticker"])
        if s is not None:
            if status == "MOVED":
                s["current_trigger"] = m["new"]
                s.pop("pending_trigger", None)
                s.pop("pending_trigger_note", None)
            else:
                s["pending_trigger"] = m["new"]
                s["pending_trigger_note"] = f"{T}: {status} {detail}"
        out.append({"ticker": m["ticker"], "old": m["old"], "new": m["new"], "status": status,
                    "detail": detail, "at_or_above_price": m.get("at_or_above_price", False)})
    _write_json(_wl_path(), wl)
    _write_json(os.path.join(logs, f"alert_result_{T}.json"), out)
    return out


def main(argv):
    if len(argv) >= 2 and argv[1] == "run":
        m = run()
        print(f"apply_results: {len(m)} alert move(s) planned")
    elif len(argv) >= 3 and argv[1] == "finish-alerts":
        o = finish_alerts(argv[2])
        print(f"apply_results: {len(o)} alert result(s): " + ", ".join(f"{x['ticker']}={x['status']}" for x in o))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
