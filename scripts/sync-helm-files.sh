#!/bin/sh
# Helm can only read files inside the chart, so copy the shared configs from infra/.
# Pass --check to fail when the chart copies are out of date.
set -eu
cd "$(dirname "$0")/.."

target=helm/files
if [ "${1:-}" = "--check" ]; then
  target=$(mktemp -d)
fi

rm -rf "$target"
mkdir -p "$target/dashboards"
cp infra/otel/config.yml "$target/otel-config.yml"
cp infra/jaeger/config.yml "$target/jaeger-config.yml"
cp infra/prometheus/prometheus.yml "$target/prometheus.yml"
cp infra/prometheus/rules/alerts.yml "$target/alerts.yml"
cp infra/alertmanager/alertmanager.yml.tmpl infra/alertmanager/entrypoint.sh "$target/"
cp infra/fluentd/fluent.conf infra/elasticsearch/bootstrap.sh "$target/"
cp infra/grafana/provisioning/datasources/datasources.yml "$target/"
cp infra/grafana/provisioning/dashboards/* "$target/dashboards/"

if [ "${1:-}" = "--check" ]; then
  diff -r "$target" helm/files || {
    echo "helm/files is stale: run scripts/sync-helm-files.sh" >&2
    exit 1
  }
  rm -rf "$target"
fi
