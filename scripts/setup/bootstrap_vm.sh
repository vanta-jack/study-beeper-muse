#!/usr/bin/env bash
# Prepare a fresh Linux VM for this study: Python deps, a Chrome with CDP for muse.ai, and
# Beeper Desktop with CDP. Idempotent; safe to re-run. Signing in is left to the human (OTPs).
#
#   bash scripts/setup/bootstrap_vm.sh [--no-beeper]
#
# Env (or repo-root .env): CHROME_CDP (default http://localhost:29229),
# BEEPER_APPIMAGE_URL (default: the build used on 2026-12-03; newer builds: https://beeper.com/download).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
# A value already in the shell wins over .env (matches scripts/env_config.py).
SHELL_CHROME_CDP="${CHROME_CDP:-}"
[ -f "$ROOT/.env" ] && set -a && . "$ROOT/.env" && set +a
CDP="${SHELL_CHROME_CDP:-${CHROME_CDP:-http://localhost:29229}}"
PORT="${CDP##*:}"
BEEPER_URL="${BEEPER_APPIMAGE_URL:-https://beeper-desktop.download.beeper.com/builds/Beeper-4.3.366-x86_64.AppImage}"
BEEPER_DIR="${BEEPER_DIR:-$HOME/beeper}"

python3 -m pip install -q -r "$ROOT/requirements.txt" \
  || python3 -m pip install -q --break-system-packages -r "$ROOT/requirements.txt"
[ -f "$ROOT/.env" ] || { cp "$ROOT/.env.example" "$ROOT/.env"; echo "created .env from .env.example: fill MUSE_EMAIL and BEEPER_EMAIL"; }

if curl -fs "$CDP/json/version" >/dev/null; then
  echo "chrome: CDP already up at $CDP"
else
  CHROME="$(command -v google-chrome || command -v chromium || command -v chromium-browser || true)"
  [ -n "$CHROME" ] || { python3 -m playwright install chromium; CHROME="$(ls -d ~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome | tail -1)"; }
  nohup "$CHROME" --headless=new --remote-debugging-port="$PORT" --user-data-dir="$HOME/.muse-chrome" \
    --no-first-run https://muse.ai/ >/tmp/muse-chrome.log 2>&1 &
  for _ in $(seq 20); do curl -fs "$CDP/json/version" >/dev/null && break; sleep 1; done
  if curl -fs "$CDP/json/version" >/dev/null; then
    echo "chrome: started with CDP at $CDP (profile ~/.muse-chrome)"
  else
    echo "chrome: FAILED to come up at $CDP; see /tmp/muse-chrome.log" >&2
    exit 1
  fi
fi

if [ "${1:-}" != "--no-beeper" ]; then
  if [ ! -x "$BEEPER_DIR/squashfs-root/beepertexts" ]; then
    mkdir -p "$BEEPER_DIR"
    curl -fL -o "$BEEPER_DIR/Beeper.AppImage" "$BEEPER_URL"
    chmod +x "$BEEPER_DIR/Beeper.AppImage"
    (cd "$BEEPER_DIR" && ./Beeper.AppImage --appimage-extract >/dev/null)
  fi
  if ! pgrep -f "squashfs-root/beepertexts" >/dev/null; then
    (cd "$BEEPER_DIR" && nohup ./squashfs-root/beepertexts --no-sandbox --remote-debugging-port=9333 \
      >"$BEEPER_DIR/app.log" 2>&1 &)
  fi
  echo "beeper: Desktop running (CDP :9333, log $BEEPER_DIR/app.log)"
fi
echo "next: python scripts/doctor.py"
