#!/usr/bin/env bash
# Removes the program. Your data and backups stay in /var/lib/audit-tracker.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }
systemctl disable --now audit-tracker 2>/dev/null || true
rm -rf /opt/audit-tracker /etc/systemd/system/audit-tracker.service /usr/local/bin/audit-tracker
systemctl daemon-reload
echo "The program was removed. Your data and backups are still in /var/lib/audit-tracker"
