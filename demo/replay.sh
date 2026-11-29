#!/bin/sh
# Offline replay of one recorded real run (no Flagsmith account needed).
# Usage: sh demo/replay.sh [seconds-between-steps]
echo "REPLAY: recorded real run of fcc against Flagsmith Cloud (skill-sandbox, Production), 29 Nov 2026. Nothing is sent anywhere."
DELAY=${1:-1}
while IFS= read -r line; do
  case "$line" in
    '$ '*|'> '*|'# '*) sleep "$DELAY" ;;
  esac
  printf '%s\n' "$line"
done < "$(dirname "$0")/replay/run.txt"
