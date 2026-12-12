#!/usr/bin/env bash
# Deploy the systemd user service from the current checkout.
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if ! command -v systemctl >/dev/null 2>&1; then
  echo "systemctl is not available."
  exit 1
fi

if [ ! -x .venv/bin/uvicorn ]; then
  echo "Missing .venv. Create it and install requirements.txt first." >&2
  exit 1
fi

git pull --ff-only
.venv/bin/pip install --no-cache-dir -r requirements.txt
systemctl --user restart decks

for _ in $(seq 1 60); do
  if curl -fsS -o /dev/null http://127.0.0.1:9000/healthz; then
    echo "decks is healthy"
    exit 0
  fi
  sleep 0.5
done

echo "decks did not become healthy; inspect:" >&2
echo "  systemctl --user status decks" >&2
echo "  journalctl _SYSTEMD_USER_UNIT=decks.service -n 100" >&2
exit 1
