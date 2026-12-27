#!/usr/bin/env sh
# Usage: ./start.sh [--down | --down-v | --logs | --test]
set -eu
cd "$(dirname "$0")"

case "${1:-up}" in
  up)
    make up
    printf '%s\n' \
      "Grafana:      http://localhost:3000" \
      "Jaeger:       http://localhost:16686" \
      "Prometheus:   http://localhost:9090" \
      "Kibana:       http://localhost:5601" \
      "Alertmanager: http://localhost:9093" \
      "Python demo:  http://localhost:8080" \
      "Node demo:    http://localhost:3001" \
      "Passwords are in .env"
    ;;
  --down) make down ;;
  --down-v) make down-v ;;
  --logs) make logs ;;
  --test) make test ;;
  *)
    echo "Usage: ./start.sh [--down | --down-v | --logs | --test]" >&2
    exit 2
    ;;
esac
