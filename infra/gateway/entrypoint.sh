#!/bin/sh
set -eu
: "${GATEWAY_PASSWORD:?}"
GATEWAY_HASH=$(caddy hash-password --plaintext "$GATEWAY_PASSWORD")
export GATEWAY_HASH
exec caddy run --config "${CADDYFILE:-/etc/caddy/Caddyfile}" --adapter caddyfile
