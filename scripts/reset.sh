#!/bin/sh
# Restore the starting state of the flags the scenarios touch (Production).
# Usage: scripts/reset.sh [app-dir]   (app-dir defaults to demo/app; its skill state and records are removed)
set -eu
cd "$(dirname "$0")/.."
. scripts/sandbox-values.sh
P=$SANDBOX_PROJECT
APP=${1:-demo/app}
fs() { flagsmith "$@" --no-input; }
fs flag update support_bot_config --value="$BOT" --type string --enable -p "$P" -e Production --yes >/dev/null 2>&1
fs flag update support_bot_config --segment enterprise --value="$BOT_ENTERPRISE" --type string -p "$P" -e Production --yes >/dev/null 2>&1
fs flag update pricing_tiers --value="$PRICING" --type string --enable -p "$P" -e Production --yes >/dev/null 2>&1
fs flag update upload_limit_mb --value="$UPLOAD_LIMIT" --type integer --enable -p "$P" -e Production --yes >/dev/null 2>&1
for who in qa-lead smoke-test; do
  for f in support_bot_config pricing_tiers upload_limit_mb; do
    fs flag delete "$f" --identifier "$who" -p "$P" -e Production --yes >/dev/null 2>&1 || true
  done
done
rm -rf "$APP/.flagsmith-change" "$APP/config-changes"
echo "reset done"
