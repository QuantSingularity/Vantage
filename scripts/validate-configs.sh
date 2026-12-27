#!/bin/sh
# Validates every config with the same tool versions that run it.
set -eu
cd "$(dirname "$0")/.."

for key in GRAFANA_PASSWORD ELASTIC_PASSWORD KIBANA_PASSWORD FLUENTD_PASSWORD \
  MONITOR_PASSWORD GATEWAY_PASSWORD; do
  export "$key=validation-only"
done

run() {
  docker run --rm -v "$PWD/infra:/infra:ro" "$@"
}

docker compose config --quiet
docker compose -f docker-compose.yml -f docker-compose.secure.yml config --quiet
docker compose -f docker-compose.yml -f docker-compose.ci.yml config --quiet

run -v "$PWD/infra/prometheus/rules:/etc/prometheus/rules:ro" \
  -v "$PWD/infra/prometheus/targets:/etc/prometheus/targets:ro" \
  --entrypoint promtool prom/prometheus:v3.13.7 check config /infra/prometheus/prometheus.yml

run --entrypoint promtool prom/prometheus:v3.13.7 test rules /infra/prometheus/tests/alerts_test.yml

run -e TEMPLATE=/infra/alertmanager/alertmanager.yml.tmpl -e RENDER_ONLY=1 \
  -e ALERT_EMAIL=ops@example.com -e SMTP_PASSWORD=placeholder \
  --entrypoint /bin/sh prom/alertmanager:v0.35.1 \
  -c 'sh /infra/alertmanager/entrypoint.sh && amtool check-config /tmp/alertmanager.yml'

run -e VANTAGE_ENVIRONMENT=ci otel/opentelemetry-collector-contrib:0.166.0 \
  validate --config=/infra/otel/config.yml

run jaegertracing/jaeger:2.20.0 validate --config=/infra/jaeger/config.yml

# shellcheck disable=SC2016
run -e GATEWAY_HOST=localhost --entrypoint /bin/sh caddy:2.11.2-alpine -c \
  'GATEWAY_HASH=$(caddy hash-password --plaintext validation) caddy validate --config /infra/gateway/Caddyfile --adapter caddyfile'

sh scripts/sync-helm-files.sh --check
