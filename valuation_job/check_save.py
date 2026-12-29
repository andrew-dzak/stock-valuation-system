#!/usr/bin/env python3
"""Parse the Sonnet check reply into logs/check_<TODAY>.json (no Claude).

  check_save.py <reply_file>     (missing/empty/unparseable file -> escalate every ticker in auto_<TODAY>.json)
Prints "ESCALATE <T>" per escalation.
"""
import datetime as dt, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from so_compare import extract_json


def main(argv):
    vj = os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__)))
    today = os.environ.get("VAL_TODAY", dt.date.today().isoformat())
    try:
        text = open(argv[0]).read() if argv else sys.stdin.read()
    except OSError:
        text = ""
    r = extract_json(text)
    ok = (isinstance(r, dict) and isinstance(r.get("escalate"), list)
          and all(isinstance(e, dict) and e.get("ticker") for e in r["escalate"]))
    if ok:
        try:  # the check reviews today's refreshes only: drop escalations of stocks not refreshed today
            done = {x.get("ticker") for x in json.load(open(os.path.join(vj, "logs", f"auto_{today}.json"))).get("results", [])}
        except (OSError, ValueError):
            done = set()
        keep = [e for e in r["escalate"] if str(e["ticker"]) in done]
        drop = [str(e["ticker"]) for e in r["escalate"] if str(e["ticker"]) not in done]
        out = {"escalate": [{"ticker": str(e["ticker"]), "reason": str(e.get("reason", ""))} for e in keep],
               "email_note": str(r.get("email_note", ""))}
        if drop:
            out["ignored"] = "not refreshed today, so not escalated: " + ", ".join(drop)
    else:
        try:
            res = json.load(open(os.path.join(vj, "logs", f"auto_{today}.json"))).get("results", [])
        except (OSError, ValueError):
            res = []
        seen = []
        for x in res:
            if x.get("ticker") and x["ticker"] not in seen:
                seen.append(x["ticker"])
        out = {"escalate": [{"ticker": t, "reason": "check reply unparseable (fail-safe)"} for t in seen],
               "email_note": "Sonnet check reply was unparseable or failed; every refreshed ticker was escalated (fail-safe)."}
    os.makedirs(os.path.join(vj, "logs"), exist_ok=True)
    p = os.path.join(vj, "logs", f"check_{today}.json")
    with open(p + ".tmp", "w") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(p + ".tmp", p)
    for e in out["escalate"]:
        print(f"ESCALATE {e['ticker']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
