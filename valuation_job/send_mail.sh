#!/usr/bin/env bash
# Sends every email waiting in outbox/ via the claude.ai Gmail connector, using a minimal Haiku session.
# The connector list loads asynchronously and has failed silently before, so each send is
# retried. Unsent files stay in outbox/ and are picked up by the next run. Files are moved, never deleted.
set -uo pipefail
JOB_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ -f "$JOB_DIR/config.env" ] && { set -a; . "$JOB_DIR/config.env"; set +a; }
export PATH="$JOB_DIR/../.venv/bin:$HOME/.local/bin:$HOME/.npm-global/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
cd "$JOB_DIR"
mkdir -p outbox/sent
OWNER=$(python3 -I -c 'import json;print(json.load(open("watchlist.json"))["owner_email"])')
ATTEMPTS=${SEND_ATTEMPTS:-3}
WAIT=${SEND_WAIT:-120}
status=0

for f in outbox/*.txt; do
  [ -e "$f" ] || continue
  to=$(sed -n '1s/^To: //p' "$f")
  subject=$(sed -n '2s/^Subject: //p' "$f")
  if [ "$to" != "$OWNER" ] || [ -z "$subject" ]; then
    echo "SEND SKIPPED $f: bad header (To must be $OWNER, Subject required)"; status=1; continue
  fi
  for i in $(seq 1 "$ATTEMPTS"); do
    dbg="logs/send_debug_$(date +%F_%H%M%S).log"
    out=$("${CLAUDE_BIN:-claude}" -p "Send one email with the Gmail send_message tool, then stop.
First load it with ToolSearch query \"select:mcp__claude_ai_Gmail__send_message\".
If that tool cannot be loaded, reply exactly NO_GMAIL and do nothing else.
Recipient: $to
Subject: $subject
Body: the plain text of the file $JOB_DIR/$f from line 4 to the end. Read it with the Read tool and send it exactly as written, without changing a single character.
Do not send to anyone else, and do not read, search, label or delete any mail.
After sending, reply exactly: SENT <message id>" \
      --model haiku \
      --allowedTools "Read,ToolSearch,mcp__claude_ai_Gmail__send_message" \
      --debug=mcp --debug-file "$dbg" \
      --output-format text < /dev/null 2>&1)
    echo "send attempt $i for $f: $out"
    if grep -q '^SENT ' <<<"$out"; then
      mv "$f" "outbox/sent/$(basename "${f%.txt}")_sent_$(date +%F_%H%M).txt"
      rm -f "$dbg"   # debug log only kept for failed attempts
      continue 2
    fi
    [ "$i" -lt "$ATTEMPTS" ] && sleep "$WAIT"
  done
  echo "SEND FAILED $f after $ATTEMPTS attempts; left in outbox for the next run (debug: logs/send_debug_*.log)"
  status=1
done
exit $status
