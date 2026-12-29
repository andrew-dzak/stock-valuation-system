#!/usr/bin/env bash
# Sonnet runners for the daily job.
#   run_sonnet.sh helper <T> | second-opinion <T> | check      (SONNET_DRY=1 prints the prompt instead of calling claude)
set -uo pipefail
VJ_DIR="${VJ_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
[ -f "$VJ_DIR/config.env" ] && { set -a; . "$VJ_DIR/config.env"; set +a; }
export PATH="$VJ_DIR/../.venv/bin:$HOME/.local/bin:$HOME/.npm-global/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
cd "$VJ_DIR" || exit 1
TODAY="${VAL_TODAY:-$(date +%F)}"
export VJ_DIR VAL_TODAY="$TODAY"
mkdir -p logs
CMD="${1:-}"; T="${2:-}"

run_claude() {  # $1 prompt, $2 tools, $3 outfile ; prints nothing, returns claude status
  if [ "${SONNET_DRY:-}" = "1" ]; then printf '%s\n' "$1"; return 0; fi
  "${CLAUDE_BIN:-claude}" -p "$1" --model sonnet --allowedTools "$2" --output-format text < /dev/null > "$3" 2>> "logs/sonnet_${CMD}_${TODAY}.err"
}

stock_field() {  # $1 ticker, $2 mode: name|currency|entry
  python3 -I - "$T" "$1" <<'PY'
import json, sys
t, mode = sys.argv[1], sys.argv[2]
s = next(x for x in json.load(open("watchlist.json"))["stocks"] if x["ticker"] == t)
print(json.dumps(s, ensure_ascii=False, indent=2) if mode == "entry" else s.get(mode, ""))
PY
}

fill() {  # $1 file -> stdout with placeholders filled
  python3 -I - "$1" "$T" "$(stock_field name)" "$TODAY" <<'PY'
import sys
f, t, n, d = sys.argv[1:5]
print(open(f).read().replace("{TICKER}", t).replace("{NAME}", n).replace("{TODAY}", d))
PY
}

case "$CMD" in
  helper)
    [ -n "$T" ] || { echo "usage: run_sonnet.sh helper <T>" >&2; exit 2; }
    WHY="$(python3 -I - "$T" "$TODAY" <<'PY'
import json, sys
t, d = sys.argv[1:3]
try:
    r = json.load(open(f"logs/route_{d}.json"))["tickers"][t].get("why", [])
except Exception:
    r = []
print("\n".join(f"Why selected: {w}" for w in r))
PY
)"
    PROMPT="$(fill HELPER.md)

Watchlist entry for $T:
$(stock_field entry)

$WHY

In cfg files the price is written as auto(\"$T\", \"price\", <number>, __file__): edit the number (the default) if you update the price."
    OUT="logs/helper_${T}_${TODAY}.json"
    run_claude "$PROMPT" "Bash,Read,Edit,Write,WebSearch,WebFetch" "$OUT" || echo "claude failed for helper $T" >&2
    [ "${SONNET_DRY:-}" = "1" ] && exit 0
    python3 -I auto_refresh.py apply-helper "$OUT" --ticker "$T"
    ;;
  second-opinion)
    [ -n "$T" ] || { echo "usage: run_sonnet.sh second-opinion <T>" >&2; exit 2; }
    PROMPT="$(fill SECOND_OPINION.md)

Reporting/trading currency: $(stock_field currency)"
    OUT="logs/so_${T}_${TODAY}.json"
    run_claude "$PROMPT" "Bash,Read,Write,WebSearch,WebFetch,Skill,ToolSearch" "$OUT" || echo "claude failed for second opinion $T" >&2
    [ "${SONNET_DRY:-}" = "1" ] && exit 0
    [ -f "$OUT" ] || : > "$OUT"
    python3 -I so_compare.py "$OUT" --ticker "$T"
    ;;
  check)
    PROMPT="$(cat CHECK.md)
"
    for k in route auto alert_moves screen precheck; do
      f="logs/${k}_${TODAY}.json"
      if [ -f "$f" ]; then PROMPT+="
### $k ($f)
$(cat "$f")
"; else PROMPT+="
### $k: missing
"; fi
    done
    # Old values (before today's refresh) for the refreshed tickers, so rules 1 and 4 can compare.
    PRIOR=$(python3 -I - "$TODAY" <<'PY' 2>/dev/null
import json, sys
t = sys.argv[1]
try:
    res = {r["ticker"] for r in json.load(open(f"logs/auto_{t}.json"))["results"]}
    wl = json.load(open(f"logs/watchlist_prerun_{t}.json"))["stocks"]
except Exception:
    sys.exit(0)
keys = ("model_date", "price_at_model", "bear", "base", "bull", "current_trigger", "trigger_rule", "risk_note")
print(json.dumps({s["ticker"]: {k: s.get(k) for k in keys} for s in wl if s["ticker"] in res}, indent=1))
PY
)
    PROMPT+="
### previous values before today's refresh (logs/watchlist_prerun_${TODAY}.json)
${PRIOR:-missing}
"
    OUT="logs/check_reply_${TODAY}.txt"
    if [ "${SONNET_DRY:-}" = "1" ]; then printf '%s\n' "$PROMPT"; exit 0; fi
    run_claude "$PROMPT" "Read" "$OUT" || { echo "claude failed for check" >&2; : > "$OUT"; }
    python3 -I check_save.py "$OUT"
    ;;
  *) echo "usage: run_sonnet.sh helper <T> | second-opinion <T> | check" >&2; exit 2 ;;
esac
