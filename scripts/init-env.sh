#!/bin/sh
# Creates .env and fills every empty password with a random value.
set -eu
cd "$(dirname "$0")/.."

[ -f .env ] || cp .env.example .env
chmod 600 .env

for key in GRAFANA_PASSWORD ELASTIC_PASSWORD KIBANA_PASSWORD FLUENTD_PASSWORD \
  MONITOR_PASSWORD GATEWAY_PASSWORD; do
  if grep -q "^$key=..*" .env; then
    continue
  fi
  value=$(od -An -N18 -tx1 /dev/urandom | tr -d ' \n')
  grep -v "^$key=" .env >.env.tmp || true
  printf '%s=%s\n' "$key" "$value" >>.env.tmp
  cat .env.tmp >.env
  rm .env.tmp
done
