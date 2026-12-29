#!/usr/bin/env bash
# Uploads the latest dashboard data (dashboard/out/dashboard_data.json) to the owner's Google Drive folder
# "Stock alerts dashboard data", where the claude.ai "Stock alerts" artifact reads the newest file on open.
# The connector cannot overwrite a file's content, so each run adds one new dated file (~105 KB). Nothing is deleted.
# Uses a minimal Haiku session; the file's bytes are passed as a sha256 file reference, never retyped by the model.
set -uo pipefail
JOB_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ -f "$JOB_DIR/config.env" ] && { set -a; . "$JOB_DIR/config.env"; set +a; }
export PATH="$JOB_DIR/../.venv/bin:$HOME/.local/bin:$HOME/.npm-global/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
cd "$JOB_DIR"
FOLDER_ID="${DRIVE_FOLDER_ID:?set DRIVE_FOLDER_ID in config.env}"
SRC="$JOB_DIR/dashboard/out/dashboard_data.json"
ATTEMPTS=${UPLOAD_ATTEMPTS:-3}
WAIT=${UPLOAD_WAIT:-120}

[ -s "$SRC" ] || { echo "UPLOAD SKIPPED: $SRC missing"; exit 1; }
SHA=$(sha256sum "$SRC" | cut -d' ' -f1)
TITLE="stock_alerts_data_$(date +%F_%H%M).json"

for i in $(seq 1 "$ATTEMPTS"); do
  dbg="logs/upload_debug_$(date +%F_%H%M%S).log"
  out=$("${CLAUDE_BIN:-claude}" -p "Upload one file to Google Drive with the create_file tool, then stop.
First load it with ToolSearch query \"select:mcp__claude_ai_Google_Drive__create_file\".
If that tool cannot be loaded, reply exactly NO_DRIVE and do nothing else.
Call create_file once with exactly these arguments and no others:
- title: $TITLE
- parentId: $FOLDER_ID
- contentMimeType: application/json
- disableConversionToGoogleType: true
- base64Content: sha256:$SHA:$SRC
The base64Content value is a file reference that the app fills in; pass it exactly as written, do not read or encode the file yourself.
Do not search, read, move, share or delete any other Drive file.
After it succeeds, reply exactly: UPLOADED <file id> <fileSize>" \
    --model haiku \
    --allowedTools "ToolSearch,mcp__claude_ai_Google_Drive__create_file" \
    --debug=mcp --debug-file "$dbg" \
    --output-format text < /dev/null 2>&1)
  echo "upload attempt $i: $out"
  if grep -q '^UPLOADED ' <<<"$out"; then
    rm -f "$dbg"
    exit 0
  fi
  [ "$i" -lt "$ATTEMPTS" ] && sleep "$WAIT"
done
echo "UPLOAD FAILED after $ATTEMPTS attempts (debug: logs/upload_debug_*.log); the artifact keeps showing the previous upload"
exit 1
