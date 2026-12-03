#!/bin/zsh
# Shared-account safe: start a Chrome that stay logged into Hudl/InStat.
# Keep-alive attaches via CDP and mints JWTs — never submits a password.
#
# Usage:
#   bash instat_chrome_debug.sh          # start (or reuse) debug Chrome
#   bash instat_chrome_debug.sh --stop   # quit that Chrome only
#
# First run: log into Hudl/InStat in the window that opens (one manual login).
# Leave this Chrome running while you scrape; LaunchAgent will harvest tokens.

set -euo pipefail

PORT="${INSTAT_CDP_PORT:-9222}"
PROFILE="${INSTAT_CHROME_PROFILE:-$HOME/.instat-chrome-cdp}"
CDP_URL="http://127.0.0.1:${PORT}"
CHROME=""
for c in \
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  "/Applications/Chromium.app/Contents/MacOS/Chromium" \
  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"
do
  if [[ -x "$c" ]]; then CHROME="$c"; break; fi
done
if [[ -z "$CHROME" ]]; then
  echo "Chrome/Chromium/Edge not found" >&2
  exit 1
fi

if [[ "${1:-}" == "--stop" ]]; then
  # Only kill Chrome instances using our profile dir
  pkill -f "--user-data-dir=${PROFILE}" 2>/dev/null || true
  echo "Stopped InStat debug Chrome (profile ${PROFILE})"
  exit 0
fi

# Already listening?
if curl -fsS "${CDP_URL}/json/version" >/dev/null 2>&1; then
  echo "CDP already up at ${CDP_URL}"
  curl -fsS "${CDP_URL}/json/version" | head -c 200; echo
  exit 0
fi

mkdir -p "$PROFILE"
echo "Starting debug Chrome…"
echo "  profile: ${PROFILE}"
echo "  cdp:     ${CDP_URL}"
echo "  If prompted, log into Hudl/InStat once in this window (manual — no auto-login)."

nohup "$CHROME" \
  --remote-debugging-port="${PORT}" \
  --remote-debugging-address=127.0.0.1 \
  --user-data-dir="${PROFILE}" \
  --no-first-run \
  --no-default-browser-check \
  "https://app.hudl.com/instat/hockey/" \
  >/tmp/instat-chrome-debug.log 2>&1 &

# Wait for CDP
for i in {1..30}; do
  if curl -fsS "${CDP_URL}/json/version" >/dev/null 2>&1; then
    echo "CDP ready at ${CDP_URL}"
    exit 0
  fi
  sleep 0.5
done
echo "Chrome started but CDP not reachable yet — check /tmp/instat-chrome-debug.log" >&2
exit 1
