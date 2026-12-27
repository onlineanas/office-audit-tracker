#!/usr/bin/env bash
# Removes the program. Your data and backups stay in /var/lib/audit-tracker.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }
if command -v systemctl >/dev/null; then systemctl disable --now audit-tracker 2>/dev/null || true; fi
if command -v pkill >/dev/null; then pkill -u audittracker -f /opt/audit-tracker/manage.py 2>/dev/null || true; fi
rm -rf /opt/audit-tracker /etc/systemd/system/audit-tracker.service /usr/local/bin/audit-tracker
if [ -d /run/systemd/system ]; then systemctl daemon-reload; fi
echo "The program was removed. Your data and backups are still in /var/lib/audit-tracker"
