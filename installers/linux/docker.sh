#!/usr/bin/env bash
# Runs the Audit Tracker in Docker on Linux.  Run: sudo bash installers/linux/docker.sh
# Without Docker, use install.sh instead. It is simpler and needs less memory.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
stop() { printf '\nStopped: %s\n' "$1" >&2; exit 1; }
command -v docker >/dev/null || stop "Docker is not installed.
Easiest: use the normal installer, which does not need Docker:  sudo bash installers/linux/install.sh
Or install Docker first: https://docs.docker.com/engine/install/  and run this again."
docker info >/dev/null 2>&1 || stop "Docker is installed but not running, or you may not use it.
Try: sudo systemctl enable --now docker   and run this again with sudo."
docker compose version >/dev/null 2>&1 || stop "Docker Compose 2 is missing.
On Ubuntu: sudo apt install docker-compose-v2   Elsewhere: https://docs.docker.com/compose/install/linux/"
echo "Docker and Docker Compose: good"

if [ -z "$(docker compose ps -q tracker 2>/dev/null)" ]; then
  for port in 8443 8080; do
    if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
      stop "another program already uses port $port. Stop that program first.
If it is the tracker itself, installed without Docker, you do not need Docker as well."
    fi
  done
fi
if [ ! -f .env ]; then
  names="$(hostname 2>/dev/null || uname -n)"
  ip="$(ip -4 route get 192.0.2.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -1 || true)"
  zone="$(cat /etc/timezone 2>/dev/null || readlink /etc/localtime 2>/dev/null | sed 's|.*/zoneinfo/||' || true)"
  printf 'AUDIT_TRACKER_HOSTNAMES=%s\nTZ=%s\n' "$names${ip:+,$ip}" "${zone:-Asia/Kolkata}" > .env
  echo "Wrote .env with this computer's name and address"
fi
docker compose up -d --build --wait || { docker compose logs --tail 20; stop "the tracker did not start. The lines above say why."; }
printf '\nReady. Open https://localhost:8443\nThe browser warns about the certificate the first time. Choose Advanced, then Proceed.\n\n'
docker compose exec -T tracker sh -c '[ ! -f /data/FIRST-LOGIN.txt ] || head -2 /data/FIRST-LOGIN.txt'
