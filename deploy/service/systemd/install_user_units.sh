#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

mkdir -p "$UNIT_DIR"
cp "$SCRIPT_DIR"/ibase-gateway.service "$UNIT_DIR"/
cp "$SCRIPT_DIR"/ibase-job-runner.service "$UNIT_DIR"/
cp "$SCRIPT_DIR"/ibase-reconcile.service "$UNIT_DIR"/
cp "$SCRIPT_DIR"/ibase-reconcile.timer "$UNIT_DIR"/

systemctl --user daemon-reload

cat <<'EOF'
Installed iBase user units into ~/.config/systemd/user.

Next steps:
1. systemctl --user enable --now ibase-gateway.service
2. systemctl --user enable --now ibase-job-runner.service
3. systemctl --user enable --now ibase-reconcile.timer

If the services must survive logout, run once:
loginctl enable-linger "$USER"

Status commands:
- systemctl --user status ibase-gateway.service
- systemctl --user status ibase-job-runner.service
- systemctl --user status ibase-reconcile.timer
- journalctl --user -u ibase-gateway.service -f
EOF
