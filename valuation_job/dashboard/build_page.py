#!/usr/bin/env python3
"""Rebuild the local stock-alert dashboard: fetch data (build_data.py), then write stock_alerts.html from template.html."""
import datetime as dt
import json
import os
import pathlib

import build_data

HERE = pathlib.Path(__file__).resolve().parent
PAGE = HERE / "stock_alerts.html"


def main():
    build_data.main()  # exits non-zero on a failed fetch, leaving the previous page in place
    watch = json.loads((HERE.parent / "watchlist.json").read_text())
    perf = HERE.parent / "performance" / "results.json"
    data = {
        "performance": json.loads(perf.read_text()) if perf.exists() else None,
        "built_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "regime": watch.get("regime"),
        "alerts": json.loads((HERE / "out" / "alerts.json").read_text()),
        "history": json.loads((HERE / "out" / "price_history.json").read_text()),
    }
    (HERE / "out" / "dashboard_data.json").write_text(json.dumps(data, separators=(",", ":")))  # uploaded to Drive by upload_dashboard.sh
    blob = json.dumps(data).replace("</", "<\\/")
    PAGE.write_text((HERE / "template.html").read_text().replace("/*DATA*/null", blob)
                    .replace("/*DRIVE_FOLDER_ID*/", os.environ.get("DRIVE_FOLDER_ID", "")))
    print(f"Wrote {PAGE}")
    write_artifact_copy(PAGE.read_text())


ART = HERE / "out" / "stock_alerts_artifact.html"


def write_artifact_copy(html):
    """Artifact-ready copy for claude.ai (published from an interactive session; headless runs cannot publish).
    The Artifact host adds its own doctype/head/body, and the viewer's theme toggle sets data-theme on <html>."""
    import re
    for tag in ("<!doctype html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
                '<meta name="viewport" content="width=device-width, initial-scale=1">', "</head>", "<body>", "</body>", "</html>"):
        html = html.replace(tag, "", 1)
    m = re.search(r"@media \(prefers-color-scheme: dark\) \{\s*:root \{(.*?)\}\s*\}", html, re.S)
    if m:
        dark = m.group(1)
        html = html.replace(m.group(0), "@media (prefers-color-scheme: dark) {\n  :root:not([data-theme=\"light\"]) {" + dark
                            + "}\n}\n:root[data-theme=\"dark\"] {" + dark + "}", 1)
    html = html.replace("by the weekday valuation job.", "by the weekday valuation job (claude.ai copy).", 1)
    ART.write_text(html.strip() + "\n")
    print(f"Wrote {ART}")


if __name__ == "__main__":
    main()
