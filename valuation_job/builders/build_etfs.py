#!/usr/bin/env python3
"""Build and verify the ETF models listed in etf_configs.py (--write also updates dashboard/etfs.json)."""
import json
import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_VJ = os.path.dirname(_HERE)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from etf_engine import build_and_verify  # noqa: E402


from etf_configs import ETFS  # noqa: E402  (yours; see templates/etf_configs.py)


def trigger(base):
    mult = json.load(open(os.path.join(_VJ, "watchlist.json")))["regime"]["trigger_multiplier"]
    return math.floor(0.85 * base * mult * 4) / 4


def write_dashboard(results):
    """Copy the model values into dashboard/etfs.json; next_event and risk_note there are kept."""
    path = os.path.join(_VJ, "dashboard", "etfs.json")
    doc = json.load(open(path))
    old = {e["ticker"]: e for e in doc["etfs"]}
    doc["_note"] = ("ETFs valued by builders/build_etfs.py (run it with --write to update this file). "
                    "Not refreshed by the daily stock job and no email alerts attached.")
    doc["etfs"] = [dict(
        ticker=c["ticker"], name=c["name"], currency="USD", yahoo=c["ticker"], trigger=trigger(r["base"]),
        bear=r["bear"], base=r["base"], bull=r["bull"],
        rule="0.85 × Base × market caution (down to 0.25; reference only, no live alert)",
        model_date=c["date"], model_file=os.path.relpath(r["dcf"], os.path.dirname(_VJ)), region=c["region"],
        expense_ratio=c["expense_ratio"], fwd_pe=c["fwd_pe"], div_yield=c["div_yield"], aum_b=c["aum_b"],
        next_event=old.get(c["ticker"], {}).get("next_event", ""), risk_note=old.get(c["ticker"], {}).get("risk_note", ""),
    ) for c, r in zip(ETFS, results)]
    with open(path, "w") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)
        f.write("\n")


def main():
    out = []
    for cfg in ETFS:
        res = build_and_verify(cfg)
        out.append(res)
        print(
            f"{res['ticker']:5} | OK | px=${cfg['price']:.2f} | "
            f"Bear/Base/Bull=${res['bear']:.2f}/${res['base']:.2f}/${res['bull']:.2f} | "
            f"disc={res['disc']*100:+.1f}% | up={res['up']*100:+.1f}% | "
            f"r={res['r']*100:.2f}% | centers={res['centers']}"
        )
    print(json.dumps(out, indent=2))
    if "--write" in sys.argv:
        write_dashboard(out)


if __name__ == "__main__":
    main()
