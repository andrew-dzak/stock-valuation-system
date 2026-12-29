#!/usr/bin/env bash
# Moves the price-alert routines listed in logs/alert_moves_<TODAY>.json (Sonnet + RemoteTrigger).
# Writes logs/alert_reply_<TODAY>.json = [{ticker,status,detail}]. Feed it to: apply_results.py finish-alerts
# Owner-approval gate: without USE_TRIGGER_HOOK=1 no claude call is made and every move is REFUSED.
# DRY_RUN=1: the agent does `get` only and reports the update body it WOULD send (logs/alert_dryrun_<TODAY>.json).
set -uo pipefail
VJ_DIR="${VJ_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
[ -f "$VJ_DIR/config.env" ] && { set -a; . "$VJ_DIR/config.env"; set +a; }
export PATH="$VJ_DIR/../.venv/bin:$HOME/.local/bin:$HOME/.npm-global/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
export VJ_DIR
cd "$VJ_DIR" || exit 1
TODAY="${VAL_TODAY:-$(date +%F)}"
MOVES="logs/alert_moves_${TODAY}.json"
REPLY="logs/alert_reply_${TODAY}.json"
DRYOUT="logs/alert_dryrun_${TODAY}.json"
mkdir -p logs

if [ ! -s "$MOVES" ] || [ "$(python3 -I -c 'import json,sys;print(len(json.load(open(sys.argv[1]))))' "$MOVES" 2>/dev/null || echo 0)" = "0" ]; then
  echo "[]" > "$REPLY"
  exit 0
fi

# fill_reply <status> <detail>: reply marking every move with one status
fill_reply() {
  python3 -I - "$MOVES" "$REPLY" "$1" "$2" <<'PY'
import json, sys
moves = json.load(open(sys.argv[1]))
out = [{"ticker": m["ticker"], "status": sys.argv[3], "detail": sys.argv[4]} for m in moves]
json.dump(out, open(sys.argv[2], "w"), indent=2, ensure_ascii=False)
PY
}

if [ "${USE_TRIGGER_HOOK:-}" != "1" ]; then
  fill_reply REFUSED "trigger hook not enabled (owner approval pending)"
  exit 0
fi

PROMPT="$(cat MOVE_ALERTS.md)"
if [ "${DRY_RUN:-}" = "1" ]; then
  PROMPT="$PROMPT

DRY RUN: do NOT call RemoteTrigger update. Use \`get\` only. For each move, build the full update body you WOULD send (keys name and job_config) and write all of them, as the JSON array [{\"ticker\",\"trigger_id\",\"body\"}], to the file $VJ_DIR/$DRYOUT (use Write via ToolSearch if available, otherwise include it in your reply). Your final reply is still ONLY the JSON array, with status REFUSED and detail \"dry run\" for every move."
fi
PROMPT="$PROMPT

Moves JSON:
$(cat "$MOVES")"

RAW="logs/alert_raw_${TODAY}.txt"
"${CLAUDE_BIN:-claude}" -p "$PROMPT" --model sonnet --settings hooks/job_settings.json --allowedTools "ToolSearch,RemoteTrigger" --output-format text < /dev/null > "$RAW" 2>> "logs/alert_raw_${TODAY}.err"

# extract the JSON array from the reply
if ! python3 -I - "$RAW" "$REPLY" <<'PY'
import json, re, sys
txt = open(sys.argv[1], errors="replace").read()
dec = json.JSONDecoder()
for m in re.finditer(r"\[", txt):
    try:
        v, _ = dec.raw_decode(txt[m.start():])
    except Exception:
        continue
    if isinstance(v, list) and v and all(isinstance(x, dict) and "ticker" in x and "status" in x for x in v):
        json.dump(v, open(sys.argv[2], "w"), indent=2, ensure_ascii=False)
        sys.exit(0)
sys.exit(1)
PY
then
  fill_reply FAILED "unparseable reply"
fi
if [ "${DRY_RUN:-}" = "1" ]; then fill_reply REFUSED "dry run"; fi
exit 0
