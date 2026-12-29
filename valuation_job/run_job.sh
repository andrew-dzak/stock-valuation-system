#!/usr/bin/env bash
# Daily valuation job. Mechanical refreshes in Python, Sonnet for
# helpers/second opinion/check, Opus only for escalated tickers. Every step logs and continues on failure.
#   DRY_RUN=1  no alert updates (move_alerts.sh dry run), no email send, no Drive upload, Opus without RemoteTrigger.
#   USE_TRIGGER_HOOK=1  let move_alerts.sh update routines through hooks/job_settings.json (owner approval needed).
set -uo pipefail
JOB_DIR=${VJ_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}
export VJ_DIR="$JOB_DIR"
export VAL_TODAY=${VAL_TODAY:-$(date +%F)}
T=$VAL_TODAY
[ -f "$JOB_DIR/config.env" ] && { set -a; . "$JOB_DIR/config.env"; set +a; }
export PATH="$JOB_DIR/../.venv/bin:$HOME/.local/bin:$HOME/.npm-global/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
CLAUDE=${CLAUDE_BIN:-claude}
cd "$JOB_DIR"
mkdir -p logs outbox/sent
LOG="logs/daily_$(date +%F_%H%M).log"
FAILS="logs/failures_${T}.json"
ESC="logs/escalate_${T}.txt"
: > "$ESC"
echo '[]' > "$FAILS"  # failures of THIS run only
log() { echo "$*" >> "$LOG"; }
fail() {  # record a pipeline step failure for the email
  log "STEP FAILED: $1"
  python3 -I -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d.append(sys.argv[2]); json.dump(d, open(p,"w"), indent=1)' "$FAILS" "$1"
}
step() { local name=$1; shift; log "--- $name $(date -Is) ---"; "$@" >> "$LOG" 2>&1 || fail "$name"; }
escalations() { grep -h '^ESCALATE ' "$@" 2>/dev/null | awk '{print $2}'; }

python3 -I -c 'import json,sys; sys.exit(0 if json.load(open("watchlist.json"))["stocks"] else 1)' \
  || { [ -n "${ALLOW_EMPTY:-}" ] || { echo "watchlist.json is missing or empty: add a stock first (see README.md)" | tee -a "$LOG"; exit 1; }; }

log "=== daily valuation job start $(date -Is) (DRY_RUN=${DRY_RUN:-0}) ==="

# 1. Precheck (prices, SEC filings) + Sonnet news screen, as before.
PRECHECK_OK=1
log "--- precheck $(date -Is) ---"
if python3 -I precheck.py check >> "$LOG" 2>&1; then
  if ! grep -q '"mode": "full"' "logs/precheck_${T}.json"; then
    SCREEN_PROMPT="$(cat SCREENER.md)
$(python3 -I precheck.py screen-input)"
    "$CLAUDE" -p "$SCREEN_PROMPT" --model sonnet --allowedTools "WebSearch,WebFetch" --output-format text < /dev/null 2>>"$LOG" \
      | python3 -I precheck.py screen-save >> "$LOG" 2>&1 || fail "news screener (its stocks go to Opus)"
  fi
  if ! python3 -I precheck.py route >> "$LOG" 2>&1; then
    rm -f "logs/route_${T}.json"; PRECHECK_OK=0; fail "route (Opus runs the fallback Step 1 for all stocks)"
  fi
else
  PRECHECK_OK=0; fail "precheck (Opus runs the fallback Step 1 for all stocks)"
fi
[ -f "logs/watchlist_prerun_${T}.json" ] || cp watchlist.json "logs/watchlist_prerun_${T}.json"  # first run of the day only

if [ "$PRECHECK_OK" = 1 ] && [ -f "logs/route_${T}.json" ]; then
  rt() { python3 -I -c 'import json,sys; r=json.load(open(sys.argv[1])); k=sys.argv[2]
print(" ".join(t for t,v in r["tickers"].items() if v["route"]==k) if k!="so" else (r["second_opinion"] or ""))' "logs/route_${T}.json" "$1"; }
  rt opus | tr ' ' '\n' | sed '/^$/d; s/^/ESCALATE /; s/$/ route/' >> "$ESC"
  # 2. Python refresh of price/rf/FX-only stocks.
  step "auto refresh" python3 -I auto_refresh.py run
  # 3. Sonnet helpers for the standalone builders, in parallel.
  for t in $(rt helper); do
    log "--- helper $t $(date -Is) ---"
    ./run_sonnet.sh helper "$t" >> "logs/helper_run_${t}_${T}.log" 2>&1 &
  done
  wait
  for t in $(rt helper); do cat "logs/helper_run_${t}_${T}.log" >> "$LOG"; done
  # 4. At most one second opinion; |diff| > 20% escalates.
  SO=$(rt so)
  if [ -n "$SO" ]; then
    log "--- second opinion $SO $(date -Is) ---"
    ./run_sonnet.sh second-opinion "$SO" > "logs/so_run_${T}.log" 2>>"$LOG" || fail "second opinion $SO"
    cat "logs/so_run_${T}.log" >> "$LOG"; grep '^ESCALATE ' "logs/so_run_${T}.log" >> "$ESC" || true
  fi
  # 5. New values + planned alert moves; cross-checks for refreshed stocks with a config; Sonnet check.
  step "apply results" python3 -I apply_results.py run
  log "--- cross-check $(date -Is) ---"
  python3 -I daily_crosscheck.py > "logs/cc_run_${T}.log" 2>>"$LOG" || fail "cross-check"
  cat "logs/cc_run_${T}.log" >> "$LOG"; grep '^ESCALATE ' "logs/cc_run_${T}.log" >> "$ESC" || true
  if python3 -I -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1]))["results"] else 1)' "logs/auto_${T}.json" 2>/dev/null; then
    log "--- sonnet check $(date -Is) ---"
    ./run_sonnet.sh check > "logs/check_run_${T}.log" 2>>"$LOG" || fail "sonnet check"
    cat "logs/check_run_${T}.log" >> "$LOG"; grep '^ESCALATE ' "logs/check_run_${T}.log" >> "$ESC" || true
  fi
  # Anything FAILED or missing goes to Opus deterministically, whatever the Sonnet check said.
  python3 -I - "$T" >> "$ESC" 2>>"$LOG" <<'PY'
import json, sys
t = sys.argv[1]
r = json.load(open(f"logs/route_{t}.json"))
try:
    res = {x["ticker"]: x for x in json.load(open(f"logs/auto_{t}.json"))["results"]}
except Exception:
    res = {}
for k, v in r["tickers"].items():
    if v["route"] in ("auto", "helper"):
        x = res.get(k)
        if x is None:
            print(f"ESCALATE {k} no {v['route']} result (step crashed)")
        elif x.get("status") != "OK":
            print(f"ESCALATE {k} {v['route']} FAILED: {str(x.get('reason', ''))[:150]}")
PY
fi

# 6. Opus only for escalated tickers (or everything if the precheck failed / full refresh: route sends all to opus).
OPUS_T=$(escalations "$ESC" | sort -u | tr '\n' ' ' | sed 's/ $//')
if [ "$PRECHECK_OK" = 0 ] || [ -n "$OPUS_T" ]; then
  if [ "$PRECHECK_OK" = 1 ]; then BRIEF="$(python3 -I precheck.py brief 2>&1)"; else BRIEF="## Precheck brief
PRECHECK FAILED: use the fallback procedure in Step 1."; fi
  PROMPT="$(cat JOB.md)

## Daily mode brief
Escalated tickers (handle ONLY these): ${OPUS_T:-ALL (precheck failed)}
Why (one line per escalation):
$(grep -h '^ESCALATE ' "$ESC" 2>/dev/null | sort -u)

### What Python/Sonnet already did today (do not redo it for other tickers)
$(python3 -I compose_email.py --for-opus 2>&1)

$BRIEF"
  if [ -n "${FORCE_TICKERS:-}" ]; then PROMPT="$PROMPT

## Override for this run
Manual run requested by the owner: force a refresh of these tickers regardless of Step 1 criteria: ${FORCE_TICKERS}. Send the summary email even if values barely changed (label the run as a manual test)."; fi
  TOOLS="Bash,Read,Write,Edit,Glob,Grep,WebSearch,WebFetch,ToolSearch,Agent,RemoteTrigger,Skill"
  [ "${DRY_RUN:-}" = "1" ] && TOOLS="${TOOLS/,RemoteTrigger/}"
  log "--- opus for: ${OPUS_T:-ALL} $(date -Is) ---"
  # Headless claude stops background helpers 10 min after the model's last turn: allow 60 min.
  rm -f "outbox/opus_${T}.md"
  if CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=3600000 "$CLAUDE" -p "$PROMPT" --model opus --allowedTools "$TOOLS" --output-format text < /dev/null >> "$LOG" 2>&1 \
     && [ -s "outbox/opus_${T}.md" ]; then OPUS_OK=1
  else OPUS_OK=0; fail "opus coordinator did not finish (no outbox/opus_${T}.md); Python alert moves kept for its tickers"; fi
  # Opus owns the alerts of the tickers it handled: drop them from the Python alert moves (only if it finished).
  [ "$OPUS_OK" = 1 ] && python3 -I -c 'import json,sys,os; p=sys.argv[1]; skip=set(sys.argv[2].split())
if os.path.exists(p):
    m=json.load(open(p)); json.dump([x for x in m if x["ticker"] not in skip], open(p,"w"), indent=2)' "logs/alert_moves_${T}.json" "$OPUS_T"
fi

# 6b. Diagnostics for everything refreshed today, whoever did it (Python, helper or Opus).
step "reported results (old ones kept, see log)" python3 -I fundamentals.py
step "chip-cycle history (old kept, see log)" python3 -I cycle.py
step "diagnostics (see log for stale stocks)" python3 -I sync_diagnostics.py
# Warnings for the email: cash counted twice, figures that differ from SEC/Yahoo data. Changes nothing.
step "model input checks" python3 -I model_checks.py
# Analysts' forecasts next to our base case. Warnings for the email, changes nothing.
step "analyst forecast check" python3 -I forecast_checks.py

# 7. Alerts (Sonnet + RemoteTrigger through the job-only hook), then state, then the email.
step "move alerts" ./move_alerts.sh
step "finish alerts" python3 -I apply_results.py finish-alerts "logs/alert_reply_${T}.json"
step "compose email" python3 -I compose_email.py
if [ "${DRY_RUN:-}" != "1" ] && [ "${SEND_EMAIL:-0}" = "1" ]; then
  step "email send" ./send_mail.sh
fi
if [ "${DRY_RUN:-}" != "1" ]; then
  step "scorecard (old results kept, see log)" python3 -I scorecard.py
fi
step "dashboard rebuild" python3 dashboard/build_page.py
if [ "${DRY_RUN:-}" != "1" ] && [ -n "${DRIVE_FOLDER_ID:-}" ]; then
  step "dashboard upload" ./upload_dashboard.sh
fi
log "=== daily valuation job end $(date -Is) ==="
