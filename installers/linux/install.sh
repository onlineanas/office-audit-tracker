#!/usr/bin/env bash
# Installs or upgrades the Audit Tracker on Ubuntu 22.04+ or Debian 12+.  Run: sudo bash installers/linux/install.sh
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }
SRC="$(cd "$(dirname "$0")/../.." && pwd)"
APP=/opt/audit-tracker
DATA=/var/lib/audit-tracker
step() { printf '\n==> %s\n' "$1"; }

step "Installing Python"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq python3 python3-venv
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Python 3.10 or newer is needed."; exit 1; }

id audittracker >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin audittracker
install -d -m 755 "$APP"
install -d -m 700 -o audittracker -g audittracker "$DATA"
as_tracker() { (cd / && runuser -u audittracker -- "$@"); }

if [ -f "$DATA/tracker.db" ] && [ -x "$APP/venv/bin/python" ]; then
  step "Backing up your data before the upgrade"
  systemctl stop audit-tracker || true
  as_tracker "$APP/venv/bin/python" "$APP/manage.py" --data "$DATA" backup
fi

step "Installing the tracker"
rm -rf "$APP/app"
cp -r "$SRC/app" "$SRC/manage.py" "$SRC/requirements.txt" "$APP/"
python3 -m venv --clear "$APP/venv"
"$APP/venv/bin/pip" install -q --disable-pip-version-check --only-binary=:all: --require-hashes -r "$APP/requirements.txt"
"$APP/venv/bin/python" -m compileall -q "$APP/app"
chown -R root:root "$APP"
chmod -R u=rwX,go=rX "$APP"
as_tracker "$APP/venv/bin/python" "$APP/manage.py" --data "$DATA" check

printf '#!/bin/sh\n[ "$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }\nexec runuser -u audittracker -- %s/venv/bin/python %s/manage.py --data %s "$@"\n' "$APP" "$APP" "$DATA" > /usr/local/bin/audit-tracker
chmod 755 /usr/local/bin/audit-tracker

step "Starting it now and at every boot"
install -m 644 "$SRC/installers/linux/audit-tracker.service" /etc/systemd/system/audit-tracker.service
systemctl daemon-reload
systemctl enable -q audit-tracker
systemctl restart audit-tracker

PORT=$(python3 -c "import json; print(json.load(open('$DATA/config.json')).get('port', 8443))")
REDIRECT=$(python3 -c "import json; print(json.load(open('$DATA/config.json')).get('http_redirect_port', 8080))")
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow "$PORT/tcp" >/dev/null
  [ "$REDIRECT" = 0 ] || ufw allow "$REDIRECT/tcp" >/dev/null
fi
for _ in $(seq 60); do
  if python3 -c "import socket; socket.create_connection(('127.0.0.1', $PORT), 2)" 2>/dev/null; then
    printf '\nReady. Open https://%s:%s\n' "$(hostname -I | awk '{print $1}')" "$PORT"
    [ ! -f "$DATA/FIRST-LOGIN.txt" ] || { echo; head -2 "$DATA/FIRST-LOGIN.txt"; }
    exit 0
  fi
  sleep 1
done
echo "The tracker did not start. Look at: journalctl -u audit-tracker"
exit 1
