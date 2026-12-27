#!/usr/bin/env bash
# Installs, repairs or upgrades the Audit Tracker on 64-bit Linux.
#   sudo bash installers/linux/install.sh           look at this computer, then add only what is missing
#   sudo bash installers/linux/install.sh --check   only look, change nothing
# It uses the Python that is there. If there is none, or it is too old, the tracker gets a private copy in its
# own folder. The system's Python and its package sources (apt, dnf, ...) are not changed.
set -Eeuo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP=/opt/audit-tracker
DATA=/var/lib/audit-tracker
NEW="$APP/new"
OLD="$APP/old"
UNIT=/etc/systemd/system/audit-tracker.service

# Fixed versions, each checked against its fingerprint before use
PY_VERSION=3.13.18
PY_BUILD=20261215
PY_SHA_x86_64=ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7
PY_SHA_aarch64=6ba18019c976442543df14609e3c8d32943a85dff417900cea3fc9290a61748d
PIP_URL=https://files.pythonhosted.org/packages/81/58/267b69da183283de67d6f1567dca30b7725f556a5a96451a096e426097e4/pip-26.3.1-py3-none-any.whl
PIP_SHA=5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb

step() { printf '\n==> %s\n' "$1"; }
row() { printf '  %-14s %s\n' "$1" "$2"; }
stop() { printf '\nStopped: %s\n' "$1" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }
as_tracker() { (cd / && runuser -u audittracker -- "$@"); }
python_ok() { "$1" -c 'import sys, venv, ssl, sqlite3, ctypes, zlib; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; }
version_of() { "$1" -c 'import platform; print(platform.python_version())'; }

CHECK_ONLY=no
case "${1:-}" in
  "") ;;
  --check) CHECK_ONLY=yes ;;
  *) stop "unknown option $1. The only option is --check." ;;
esac
[ "$(id -u)" = 0 ] || stop "administrator rights are needed. Run: sudo bash installers/linux/install.sh"
[ -f "$SRC/manage.py" ] && [ -f "$SRC/app/config.py" ] || stop "the program files are missing. Extract the whole ZIP and run this inside it."

# ---------------------------------------------------------------- look first
step "Checking this computer"
. /etc/os-release 2>/dev/null || true
MACHINE="$(uname -m)"
row "System" "${PRETTY_NAME:-Linux}, $MACHINE"
case "$MACHINE" in x86_64|aarch64) ;; *) stop "a 64-bit Intel, AMD or ARM processor is needed." ;; esac
[ "$(getconf LONG_BIT)" = 64 ] || stop "this is a 32-bit Linux. A 64-bit one is needed."
getconf GNU_LIBC_VERSION >/dev/null 2>&1 || stop "this Linux (such as Alpine) lacks the usual C library. Use Docker: see docs/INSTALL-GUIDE.md."
for tool in runuser useradd tar sha256sum; do have "$tool" || stop "the command '$tool' is missing. Install it with your system's package manager and run this again."; done

MEMORY=$(awk '/^MemTotal/ {print int($2/1024)}' /proc/meminfo)
if [ "$MEMORY" -lt 450 ]; then row "Memory" "$MEMORY MB. Very little: it may be slow or stop during a large export"
else row "Memory" "$MEMORY MB, enough"; fi
PLACE=/opt; [ -d "$PLACE" ] || PLACE=/
FREE=$(df -Pm "$PLACE" | awk 'NR==2 {print $4}')
[ "$FREE" -ge 500 ] || stop "only $FREE MB is free on the disk with $PLACE. Free up at least 500 MB."
row "Disk" "$FREE MB free, enough"

WAS="$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$APP/app/config.py" 2>/dev/null || true)"
NOW="$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$SRC/app/config.py")"
if [ -n "$WAS" ] && [ "$WAS" = "$NOW" ]; then row "Tracker" "version $WAS is installed, will be checked and repaired. Your data is kept"
elif [ -n "$WAS" ]; then row "Tracker" "version $WAS is installed, will become $NOW. Your data is kept"
elif [ -f "$DATA/tracker.db" ]; then row "Tracker" "data from an earlier installation found, it is kept"
else row "Tracker" "not installed yet, version $NOW will be installed"; fi

PRIVATE="$APP/python-$PY_VERSION"
PYTHON=""
SYSTEM_PYTHON="$(command -v python3 || true)"
if [ -n "$SYSTEM_PYTHON" ] && python_ok "$SYSTEM_PYTHON"; then
  PYTHON="$SYSTEM_PYTHON"
  row "Python" "$(version_of "$PYTHON"), good"
elif [ -x "$PRIVATE/bin/python3" ] && python_ok "$PRIVATE/bin/python3"; then
  PYTHON="$PRIVATE/bin/python3"
  row "Python" "$PY_VERSION, the tracker's own copy, good"
elif [ -n "$SYSTEM_PYTHON" ]; then
  row "Python" "$(version_of "$SYSTEM_PYTHON" 2>/dev/null || echo unknown) is too old or incomplete. A private $PY_VERSION will be added (32 MB); yours stays"
else
  row "Python" "missing. A private $PY_VERSION will be added (32 MB)"
fi

# The parts are kept when they fit this Python and this version of the tracker
mark() { echo "$(sha256sum < "$SRC/requirements.txt" | cut -d' ' -f1) $1 $(version_of "$1")"; }
PARTS=missing
if [ -n "$PYTHON" ] && [ "$(cat "$APP/venv/.ready" 2>/dev/null || true)" = "$(mark "$PYTHON")" ] \
   && "$APP/venv/bin/python" -c 'import flask, cheroot, openpyxl, defusedxml, cryptography' >/dev/null 2>&1; then
  PARTS=good
  row "Program parts" "all there and up to date"
else
  row "Program parts" "missing or older, will be downloaded (about 10 MB)"
fi
SYSTEMD=no
if [ -d /run/systemd/system ]; then SYSTEMD=yes; row "Service" "systemd, so it starts with the computer"
else row "Service" "no systemd here, so you start the tracker yourself"; fi
row "Web server" "included. Apache, nginx, XAMPP or Docker are not needed"
if [ "$CHECK_ONLY" = yes ]; then printf '\nOnly checked, nothing was changed. To install: sudo bash installers/linux/install.sh\n'; exit 0; fi

# ------------------------------------------- fetch what is missing, while an installed tracker keeps running
SWAPPED=no
undo() {
  code=$?
  trap - EXIT
  [ "$code" != 0 ] || exit 0
  set +e
  if [ "$SWAPPED" = yes ] && [ -d "$OLD/app" ]; then
    [ "$SYSTEMD" = no ] || systemctl stop audit-tracker
    for part in app manage.py requirements.txt venv; do
      [ -e "$OLD/$part" ] || continue
      rm -rf "${APP:?}/$part"; mv "$OLD/$part" "$APP/"
    done
    [ "$SYSTEMD" = no ] || systemctl start audit-tracker
    echo "The version you had before was put back." >&2
  fi
  rm -rf "$NEW" "$OLD"
  echo "The installation did not finish. Your data was not removed. It is safe to run this again." >&2
  exit "$code"
}
trap undo EXIT

add_downloader() {     # only for bare systems without curl, wget and Python
  step "Installing curl"
  if have apt-get; then
    # One broken package source must not stop this: the others may be enough
    apt-get update -q || echo "Some package sources of this computer have a fault. Trying without them."
    DEBIAN_FRONTEND=noninteractive apt-get install -yq curl ca-certificates || true
  elif have dnf; then dnf install -yq curl ca-certificates || true
  elif have yum; then yum install -yq curl ca-certificates || true
  elif have zypper; then zypper -nq install curl ca-certificates || true
  elif have pacman; then pacman -Sy --noconfirm --needed curl ca-certificates || true
  fi
  have curl || stop "curl or wget is needed to download. Install one of them and run this again."
}

fetch() {     # address, file, fingerprint
  if ! have curl && ! have wget && [ -z "$SYSTEM_PYTHON" ]; then add_downloader; fi
  local try
  for try in 1 2 3; do
    rm -f "$2"
    if have curl; then curl -fL --connect-timeout 20 -sS -o "$2" "$1" || true
    elif have wget; then wget -q -T 20 -t 1 -O "$2" "$1" || true
    else "$SYSTEM_PYTHON" -c 'import sys, urllib.request as u; u.urlretrieve(sys.argv[1], sys.argv[2])' "$1" "$2" || true; fi
    if [ -s "$2" ] && echo "$3  $2" | sha256sum -c --status; then return 0; fi
    [ "$try" = 3 ] || { echo "The download did not work. Trying again."; sleep $((try * 3)); }
  done
  stop "could not download $1
Check that this computer has internet and that its clock is right (it says $(date '+%d %b %Y, %H:%M')). An office firewall can also block it."
}

mkdir -p "$APP"
rm -rf "$NEW" "$OLD"
mkdir "$NEW"
if [ -z "$PYTHON" ]; then
  step "Downloading Python $PY_VERSION for the tracker"
  sha="PY_SHA_$MACHINE"
  fetch "https://github.com/astral-sh/python-build-standalone/releases/download/$PY_BUILD/cpython-$PY_VERSION%2B$PY_BUILD-$MACHINE-unknown-linux-gnu-install_only_stripped.tar.gz" "$NEW/python.tar.gz" "${!sha}"
  tar -xzf "$NEW/python.tar.gz" -C "$NEW" --no-same-owner
  rm -rf "$PRIVATE" "$NEW/python.tar.gz"
  mv "$NEW/python" "$PRIVATE"
  PYTHON="$PRIVATE/bin/python3"
  python_ok "$PYTHON" || stop "the downloaded Python does not run on this system. Use Docker: see docs/INSTALL-GUIDE.md."
fi
if [ "$PARTS" = missing ]; then
  step "Downloading the program parts"
  # pip comes from a checked file, because Debian, Ubuntu and Parrot leave it out of their Python
  fetch "$PIP_URL" "$NEW/pip-26.3.1-py3-none-any.whl" "$PIP_SHA"
  "$PYTHON" -m venv --without-pip "$NEW/venv"
  "$NEW/venv/bin/python" "$NEW/pip-26.3.1-py3-none-any.whl/pip" install -q --disable-pip-version-check --no-cache-dir --retries 5 \
    --root-user-action=ignore --only-binary=:all: --require-hashes -r "$SRC/requirements.txt" \
    || stop "the program parts could not be downloaded. Check the internet connection and run this again."
  mark "$PYTHON" > "$NEW/venv/.ready"
fi
cp -r "$SRC/app" "$SRC/manage.py" "$SRC/requirements.txt" "$NEW/"
READY="$APP/venv"; [ "$PARTS" = good ] || READY="$NEW/venv"

# ----------------------------------------------------------------- change over
step "Installing the tracker"
NOLOGIN="$(command -v nologin || echo /bin/false)"
id audittracker >/dev/null 2>&1 || useradd --system --user-group --home-dir "$DATA" --shell "$NOLOGIN" audittracker
install -d -m 700 -o audittracker -g audittracker "$DATA"
chown -R root:root "$APP"
chmod -R u=rwX,go=rX "$APP"

if [ "$SYSTEMD" = yes ]; then systemctl stop audit-tracker 2>/dev/null || true
elif [ -n "$WAS" ] && have pkill; then pkill -u audittracker -f "$APP/manage.py" || true; sleep 2; fi
if [ -f "$DATA/tracker.db" ]; then
  echo "Backing up your data first"
  as_tracker "$READY/bin/python" "$NEW/manage.py" --data "$DATA" backup
fi
mkdir "$OLD"
SWAPPED=yes
for part in app manage.py requirements.txt venv; do
  [ -e "$NEW/$part" ] || continue
  [ ! -e "$APP/$part" ] || mv "$APP/$part" "$OLD/"
  mv "$NEW/$part" "$APP/"
done
"$APP/venv/bin/python" -m compileall -q "$APP/app"
chmod -R u=rwX,go=rX "$APP"
have restorecon && restorecon -R "$APP" >/dev/null 2>&1 || true      # Fedora and Red Hat label files by place
FIRST_TIME=no; [ -f "$DATA/config.json" ] || FIRST_TIME=yes
as_tracker "$APP/venv/bin/python" "$APP/manage.py" --data "$DATA" check

if [ "$FIRST_TIME" = yes ]; then     # a new installation moves away from ports another program uses
  as_tracker "$APP/venv/bin/python" - "$DATA/config.json" <<'PY'
import json, socket, sys
def free(port):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False
c = json.load(open(sys.argv[1]))
if not free(c["port"]):
    new = next((p for p in (9443, 10443, 18443, 28443) if free(p)), None)
    if new:
        print(f"Another program uses port {c['port']}, so the tracker uses {new}")
        c["port"] = new
if not free(c["http_redirect_port"]):
    print(f"Another program uses port {c['http_redirect_port']}. That is fine: always type https:// in the address")
    c["http_redirect_port"] = 0
json.dump(c, open(sys.argv[1], "w"), indent=2)
PY
fi

cat > /usr/local/bin/audit-tracker <<END
#!/bin/sh
[ "\$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }
cd / && exec runuser -u audittracker -- $APP/venv/bin/python $APP/manage.py --data $DATA "\$@"
END
chmod 755 /usr/local/bin/audit-tracker

setting() { "$APP/venv/bin/python" -c "import json, sys; print(json.load(open('$DATA/config.json', encoding='utf-8-sig')).get(sys.argv[1], int(sys.argv[2])))" "$1" "$2"; }
PORT=$(setting port 8443)
REDIRECT=$(setting http_redirect_port 8080)
for p in "$PORT" "$REDIRECT"; do
  [ "$p" != 0 ] || continue
  if have ufw && ufw status 2>/dev/null | grep -q "Status: active"; then ufw allow "$p/tcp" >/dev/null || true; fi
  if have firewall-cmd && firewall-cmd --state >/dev/null 2>&1; then
    firewall-cmd -q --permanent --add-port="$p/tcp" || true
    firewall-cmd -q --add-port="$p/tcp" || true
  fi
done

ADDRESS=$(cd "$APP" && "$APP/venv/bin/python" -c "from app.server import addresses; print((addresses() or ['localhost'])[0])")
ready() {
  printf '\nReady. On this computer open:      https://localhost:%s\n' "$PORT"
  printf 'On other computers in the office:  https://%s:%s\n' "$ADDRESS" "$PORT"
  case "$ADDRESS" in 10.0.2.*) echo "This looks like VirtualBox with NAT, where other computers cannot use that address. See VirtualBox in docs/INSTALL-GUIDE.md." ;; esac
  echo "The browser warns about the certificate the first time. Choose Advanced, then Proceed."
  [ ! -f "$DATA/FIRST-LOGIN.txt" ] || { echo; head -2 "$DATA/FIRST-LOGIN.txt"; }
}
finish() {
  for p in "$APP"/python-*; do [ "$p" = "$PRIVATE" ] || rm -rf "$p"; done
  rm -rf "$NEW" "$OLD"
  trap - EXIT
}

if [ "$SYSTEMD" = no ]; then
  finish
  ready
  printf '\nThis system does not start it by itself. Start it with: sudo audit-tracker run\n'
  echo "To start it with the computer, run 'sudo crontab -e' and add: @reboot /usr/local/bin/audit-tracker run"
  exit 0
fi

step "Starting it now and at every boot"
install -m 644 "$SRC/installers/linux/audit-tracker.service" "$UNIT"
systemctl daemon-reload
systemctl enable -q audit-tracker
systemctl restart audit-tracker
for _ in $(seq 90); do
  if "$APP/venv/bin/python" -c "import socket; socket.create_connection(('127.0.0.1', $PORT), 2)" 2>/dev/null && systemctl is-active -q audit-tracker; then
    finish
    ready
    exit 0
  fi
  sleep 1
done
journalctl -u audit-tracker --no-pager -n 15 >&2 || true
stop "the tracker did not start. The lines above say why."
