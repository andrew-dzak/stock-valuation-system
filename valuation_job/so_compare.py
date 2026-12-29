#!/usr/bin/env python3
"""Store a second-opinion reply in watchlist.json (no Claude).

  so_compare.py <reply_file> --ticker T
Prints "ESCALATE <T> diff <pct>" when |diff_pct| > 0.20. Appends to logs/so_result_<TODAY>.json.
"""
import datetime as dt, json, os, sys


def paths():
    vj = os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__)))
    today = os.environ.get("VAL_TODAY", dt.date.today().isoformat())
    return vj, today


def extract_json(text):
    dec = json.JSONDecoder()
    i = text.find("{")
    while i != -1:
        try:
            obj, _ = dec.raw_decode(text, i)
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass
        i = text.find("{", i + 1)
    return None


def save_wl(path, w):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(w, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def main(argv):
    if "--ticker" not in argv or len(argv) < 3:
        print("usage: so_compare.py <reply_file> --ticker T", file=sys.stderr)
        return 2
    ticker = argv[argv.index("--ticker") + 1]
    fpath = next(a for a in argv if a != "--ticker" and a != ticker)
    vj, today = paths()
    wl_path = os.path.join(vj, "watchlist.json")
    w = json.load(open(wl_path))
    stock = next((s for s in w["stocks"] if s["ticker"] == ticker), None)
    if stock is None:
        print(f"unknown ticker {ticker}", file=sys.stderr)
        return 2
    try:
        text = open(fpath).read()
    except OSError:
        text = ""
    r = extract_json(text)
    cur_base, cur_bull = stock.get("base"), stock.get("bull")
    result = {"ticker": ticker, "status": None, "current_base": cur_base, "so_base": None,
              "diff_pct": None, "escalate": False, "model_file": None, "key_assumptions": None}

    reason = None
    if r is None:
        reason = "reply unparseable"
    elif str(r.get("status", "")).upper() != "OK":
        reason = r.get("reason_if_failed") or r.get("status") or "no status"
    elif any(num(r.get(k)) is None for k in ("bear", "base", "bull")):
        reason = "missing bear/base/bull"
    if reason is None and not cur_base and not cur_bull:
        reason = "no current Base or Bull to compare"

    if reason is not None:
        stock["second_opinion"] = {"date": today, "status": f"FAILED: {reason}"}
        result["status"] = stock["second_opinion"]["status"]
        print(f"{ticker} second opinion FAILED: {reason}")
    else:
        status = "OK"
        if cur_base:
            diff = r["base"] / cur_base - 1
        else:
            diff = r["bull"] / cur_bull - 1
            status = "OK (current Base is $0; diff_pct compares Bull values)"
        diff = round(diff, 4)
        stock["second_opinion"] = {"date": today, "bear": r["bear"], "base": r["base"], "bull": r["bull"],
                                   "diff_pct": diff, "model_file": r.get("model_file"), "status": status}
        result.update(status=status, so_base=r["base"], diff_pct=diff, model_file=r.get("model_file"),
                      key_assumptions=r.get("key_assumptions"), escalate=abs(diff) > 0.20)
        print(f"{ticker} second opinion: base {r['base']} vs current {cur_base} (diff {diff:+.1%})")
        if result["escalate"]:
            print(f"ESCALATE {ticker} diff {diff}")
    save_wl(wl_path, w)

    rp = os.path.join(vj, "logs", f"so_result_{today}.json")
    try:
        rows = json.load(open(rp))
    except (OSError, ValueError):
        rows = []
    rows = [x for x in rows if x.get("ticker") != ticker] + [result]
    tmp = rp + ".tmp"
    with open(tmp, "w") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, rp)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
