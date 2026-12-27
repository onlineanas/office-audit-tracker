#!/usr/bin/env bash
# For the automatic tests: tries the installer in an empty container that has the repository at /src.
set -euo pipefail
[ -z "${PREPARE:-}" ] || sh -c "$PREPARE" >/dev/null
cp -r /src /tmp/tracker
cd /tmp/tracker
bash installers/linux/install.sh --check
[ ! -e /opt/audit-tracker ]
bash installers/linux/install.sh
PY=/opt/audit-tracker/venv/bin/python
DATA=/var/lib/audit-tracker
(audit-tracker run >/tmp/run.log 2>&1 &)
sleep 5
"$PY" installers/check_install.py https://localhost:8443 "$(sed -n 's/^Password: //p' $DATA/FIRST-LOGIN.txt)" || { cat /tmp/run.log; exit 1; }
bash installers/linux/install.sh | tee /tmp/again.log
grep -q "all there and up to date" /tmp/again.log      # the second time nothing is downloaded
[ "$("$PY" -c "import sqlite3; print(sqlite3.connect('$DATA/tracker.db').execute('select count(*) from projects').fetchone()[0])")" = 1 ]
bash installers/linux/uninstall.sh
[ -f $DATA/tracker.db ] && [ ! -e /opt/audit-tracker ]
