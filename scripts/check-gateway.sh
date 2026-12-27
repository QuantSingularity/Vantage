#!/bin/sh
# Usage: GATEWAY_PASSWORD=... check-gateway.sh <path to the gateway root certificate>
set -eu
ca="${1:?path to root certificate}"
: "${GATEWAY_PASSWORD:?}"
host="${GATEWAY_HOST:-localhost}"
status=0

code() {
  curl -s -o /dev/null -w '%{http_code}' --max-time 10 --cacert "$ca" "$@" || true
}

wait_for_upstream() {
  attempts=0
  until case "$(code -u "vantage:$GATEWAY_PASSWORD" "https://$host:$1/")" in
    000 | 502 | 503) false ;;
    *) true ;;
    esac do
    attempts=$((attempts + 1))
    if [ "$attempts" -ge 60 ]; then
      echo "FAIL port $1 never became ready"
      return 1
    fi
    sleep 5
  done
}

expect() {
  if [ "$2" = "$3" ]; then
    echo "PASS $1"
  else
    echo "FAIL $1: expected $2, got $3"
    status=1
  fi
}

for port in 3000 5601 9090 9093 16686 4318; do
  wait_for_upstream "$port" || status=1
done

for port in 9090 9093 16686 4318; do
  expect "port $port rejects anonymous requests" 401 "$(code "https://$host:$port/")"
  expect "port $port rejects a wrong password" 401 "$(code -u vantage:wrong "https://$host:$port/")"
done

expect "plain HTTP is refused" 400 "$(code "http://$host:9090/")"
expect "Elasticsearch is not published" 000 "$(code "http://$host:9200/")"

exit "$status"
