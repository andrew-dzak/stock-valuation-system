#!/usr/bin/env bash
# First-time setup: ./setup.sh [your@email]      Safe to run again: it never overwrites your files.
set -euo pipefail
cd "$(dirname "$0")"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' || { echo "Python 3.12 or newer is required"; exit 1; }
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
V=valuation_job; T=$V/templates
put() { if [ -e "$2" ]; then echo "kept     $2"; else mkdir -p "$(dirname "$2")"; cp "$T/$1" "$2"; echo "created  $2"; fi; }
new_watchlist=0; [ -e $V/watchlist.json ] || new_watchlist=1
put watchlist.json $V/watchlist.json
put config.env $V/config.env
put market_inputs.py $V/builders/market_inputs.py
put etf_configs.py $V/builders/etf_configs.py
put model_checks.json $V/model_checks.json
put model_edits.json $V/model_edits.json
put cycle_inputs.json $V/cycle_inputs.json
put fundamentals.json $V/fundamentals.json
put reference.json $V/providers/reference.json
put etfs.json $V/dashboard/etfs.json
put one_off_alerts.json $V/dashboard/one_off_alerts.json
mkdir -p models $V/logs $V/outbox/sent $V/performance $V/forecasts $V/second_opinion $V/crosscheck/configs
if [ $new_watchlist = 1 ]; then
  .venv/bin/python - "$V/watchlist.json" "${1:-}" <<'PY'
import datetime, json, sys
p, email = sys.argv[1:]
w = json.load(open(p))
w["owner_email"], w["regime"]["epoch_date"] = email, datetime.date.today().isoformat()
json.dump(w, open(p, "w"), indent=1); open(p, "a").write("\n")
PY
fi
echo
command -v soffice >/dev/null || command -v libreoffice >/dev/null || echo "MISSING: LibreOffice (needed to calculate the Excel models)"
command -v claude >/dev/null || echo "MISSING: Claude Code (https://claude.com/claude-code)"
echo "Done. Next: read README.md, or start 'claude' in this folder and say: help me add my first stock"
