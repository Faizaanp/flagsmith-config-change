#!/bin/sh
# Create the sandbox project used by the demo and the evals.
# Safe to re-run: it creates what is missing and resets values.
# Needs: Flagsmith CLI v2, logged in (`flagsmith login`) or FLAGSMITH_API_KEY.
set -eu
cd "$(dirname "$0")/.."
. scripts/sandbox-values.sh
P=$SANDBOX_PROJECT
fs() { flagsmith "$@" --no-input; }

fs project get "$P" >/dev/null 2>&1 || fs project create "$P"
for E in Development Production; do
  fs env get "$E" -p "$P" >/dev/null 2>&1 || fs env create "$E" -p "$P"
done

feature() { # name value description
  fs feature get "$1" -p "$P" >/dev/null 2>&1 || fs feature create "$1" -p "$P" --value "$2" --enabled --description "$3"
}
feature support_bot_config "$BOT" "Support bot model, temperature and system prompt (JSON)"
feature pricing_tiers "$PRICING" "Plans and prices shown on the pricing page (JSON)"
feature upload_limit_mb "$UPLOAD_LIMIT" "Max upload size in MB for free users"
feature max_team_size 5 "Seats on the free plan"
feature banner_text "Welcome to Acme" "Homepage banner"
for f in new_checkout dark_mode maintenance_mode beta_dashboard; do
  fs feature get "$f" -p "$P" >/dev/null 2>&1 || fs feature create "$f" -p "$P" --description "Boolean flag"
done
fs feature get search_algorithm -p "$P" >/dev/null 2>&1 || \
  fs feature create search_algorithm -p "$P" --value classic --enabled --description "A/B: search ranking" \
    --variants '[{"value":"semantic","weight":50}]'

seg() { # name property value
  fs segment get "$1" -p "$P" >/dev/null 2>&1 || fs segment create "$1" -p "$P" --description "$1" \
    --rules "{\"type\":\"ALL\",\"rules\":[{\"type\":\"ANY\",\"conditions\":[{\"property\":\"$2\",\"operator\":\"EQUAL\",\"value\":\"$3\"}]}]}"
}
seg enterprise plan enterprise
seg beta-testers beta true

for E in Development Production; do
  fs flag update support_bot_config --value="$BOT" --type string --enable -p "$P" -e "$E" --yes
  fs flag update pricing_tiers --value="$PRICING" --type string --enable -p "$P" -e "$E" --yes
  fs flag update upload_limit_mb --value="$UPLOAD_LIMIT" --type integer --enable -p "$P" -e "$E" --yes
  fs flag enable dark_mode -p "$P" -e "$E" --yes
done
fs flag update support_bot_config --segment enterprise --value="$BOT_ENTERPRISE" --type string -p "$P" -e Production --yes
fs flag disable dark_mode --identifier alice -p "$P" -e Production --yes

PID=$(fs project get "$P" --jq .id)
KEY=$(fs env get Production -p "$P" --jq .api_key)
printf '{\n  "project": %s,\n  "environment": "%s"\n}\n' "$PID" "$KEY" > demo/app/flagsmith.json
echo "seeded project $P (id $PID); demo/app/flagsmith.json points at Production"
