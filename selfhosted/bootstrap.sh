#!/bin/sh
# Start open-source Flagsmith locally and print the env vars the skill needs.
# Usage: sh selfhosted/bootstrap.sh     (needs Docker; local use only)
set -eu
cd "$(dirname "$0")"
docker compose up -d
printf 'waiting for Flagsmith'
until curl -sf http://localhost:8000/health/liveness/ >/dev/null 2>&1; do printf '.'; sleep 3; done; echo
PW="local-$(openssl rand -hex 8)"
docker compose exec -T -e DJANGO_SUPERUSER_PASSWORD="$PW" -e DJANGO_SUPERUSER_EMAIL=admin@example.com \
  -e DJANGO_SUPERUSER_FIRST_NAME=Local -e DJANGO_SUPERUSER_LAST_NAME=Admin \
  flagsmith python manage.py createsuperuser --noinput --sign_up_type NO_INVITE >/dev/null 2>&1 || true
TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/login/ -H 'Content-Type: application/json' \
  -d "{\"email\":\"admin@example.com\",\"password\":\"$PW\"}" | python3 -c 'import json,sys;print(json.load(sys.stdin)["key"])')
ORG=$(curl -s -X POST http://localhost:8000/api/v1/organisations/ -H "Authorization: Token $TOKEN" \
  -H 'Content-Type: application/json' -d '{"name":"Local Sandbox"}' | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])')
KEY=$(curl -s -X POST "http://localhost:8000/api/v1/organisations/$ORG/master-api-keys/" -H "Authorization: Token $TOKEN" \
  -H 'Content-Type: application/json' -d '{"name":"agent-config-change","is_admin":true}' | python3 -c 'import json,sys;print(json.load(sys.stdin)["key"])')
echo "Dashboard: http://localhost:8000  (admin@example.com / $PW)"
echo "Run this in your shell, then: sh scripts/seed.sh"
echo "export FLAGSMITH_API_URL=http://localhost:8000 FLAGSMITH_SDK_API_URL=http://localhost:8000 FLAGSMITH_API_KEY_localhost_8000=$KEY"
