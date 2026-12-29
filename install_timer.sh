#!/usr/bin/env bash
# Linux: run the job Monday to Friday at 07:30 with a systemd user timer.   ./install_timer.sh [HH:MM]
set -euo pipefail
cd "$(dirname "$0")"
AT="${1:-07:30}"; U="$HOME/.config/systemd/user"; mkdir -p "$U"
cat > "$U/stock-valuation.service" <<EOF
[Unit]
Description=Daily stock valuation refresh (Claude Code headless)

[Service]
Type=oneshot
ExecStart="$PWD/valuation_job/run_job.sh"
TimeoutStartSec=4h
EOF
cat > "$U/stock-valuation.timer" <<EOF
[Unit]
Description=Run the stock valuation refresh on weekdays

[Timer]
OnCalendar=Mon..Fri *-*-* $AT:00
Persistent=true
RandomizedDelaySec=10min

[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now stock-valuation.timer
systemctl --user list-timers stock-valuation.timer --no-pager
echo "To let it run while you are logged out: loginctl enable-linger $USER"
echo "To stop it: systemctl --user disable --now stock-valuation.timer"
