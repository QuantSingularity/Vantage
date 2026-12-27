#!/bin/sh
# Creates the log retention policy, index template, Kibana data view and saved searches.
set -eu

ES_URL="${ELASTICSEARCH_URL:-http://localhost:9200}"
KIBANA_URL="${KIBANA_URL:-http://localhost:5601}"
: "${ELASTIC_PASSWORD:?}" "${KIBANA_PASSWORD:?}" "${FLUENTD_PASSWORD:?}" "${MONITOR_PASSWORD:?}"
AUTH="elastic:$ELASTIC_PASSWORD"

wait_for() {
  attempts=0
  until curl -sf -u "$AUTH" "$1" | grep -q "$2"; do
    attempts=$((attempts + 1))
    if [ "$attempts" -ge 60 ]; then
      echo "Timed out waiting for $1" >&2
      exit 1
    fi
    sleep 5
  done
}

send() {
  curl -sS --fail-with-body -u "$AUTH" -X "$1" "$2" \
    -H 'Content-Type: application/json' -H 'kbn-xsrf: true' -d "$3" >/dev/null
}

saved_search() {
  send POST "$KIBANA_URL/api/saved_objects/search/$1?overwrite=true" "{
    \"attributes\": {
      \"title\": \"$2\",
      \"columns\": [\"service\", \"level\", \"message\", \"trace_id\", \"http.route\"],
      \"sort\": [[\"@timestamp\", \"desc\"]],
      \"kibanaSavedObjectMeta\": {
        \"searchSourceJSON\": \"{\\\"query\\\":{\\\"query\\\":\\\"$3\\\",\\\"language\\\":\\\"kuery\\\"},\\\"filter\\\":[],\\\"indexRefName\\\":\\\"kibanaSavedObjectMeta.searchSourceJSON.index\\\"}\"
      }
    },
    \"references\": [{
      \"name\": \"kibanaSavedObjectMeta.searchSourceJSON.index\",
      \"type\": \"index-pattern\",
      \"id\": \"vantage-logs\"
    }]
  }"
}

wait_for "$ES_URL/_cluster/health" '"status":"\(green\|yellow\)"'

send POST "$ES_URL/_security/user/kibana_system/_password" \
  "{\"password\": \"$KIBANA_PASSWORD\"}"
send PUT "$ES_URL/_security/role/vantage_writer" '{
  "cluster": ["monitor"],
  "indices": [{"names": ["vantage-*"], "privileges": ["index", "create_index", "auto_configure"]}]
}'
send PUT "$ES_URL/_security/role/vantage_monitor" '{
  "cluster": ["monitor"],
  "indices": [
    {"names": ["*"], "privileges": ["monitor"]},
    {"names": ["vantage-*"], "privileges": ["read", "view_index_metadata"]}
  ]
}'
send PUT "$ES_URL/_security/user/fluentd" \
  "{\"password\": \"$FLUENTD_PASSWORD\", \"roles\": [\"vantage_writer\"]}"
send PUT "$ES_URL/_security/user/vantage_monitor" \
  "{\"password\": \"$MONITOR_PASSWORD\", \"roles\": [\"vantage_monitor\"]}"
echo "Service accounts configured"

send PUT "$ES_URL/_ilm/policy/vantage-logs-policy" '{
  "policy": {
    "phases": {
      "warm": {"min_age": "3d", "actions": {"forcemerge": {"max_num_segments": 1}}},
      "delete": {"min_age": "30d", "actions": {"delete": {}}}
    }
  }
}'

send PUT "$ES_URL/_index_template/vantage-logs" '{
  "index_patterns": ["vantage-logs-*", "vantage-misc-*"],
  "template": {
    "settings": {
      "number_of_shards": 1,
      "number_of_replicas": 0,
      "index.lifecycle.name": "vantage-logs-policy"
    },
    "mappings": {
      "properties": {
        "@timestamp": {"type": "date"},
        "level": {"type": "keyword"},
        "message": {"type": "text"},
        "service": {"type": "keyword"},
        "environment": {"type": "keyword"},
        "version": {"type": "keyword"},
        "trace_id": {"type": "keyword"},
        "span_id": {"type": "keyword"},
        "host": {"type": "keyword"},
        "logger": {"type": "keyword"},
        "http": {
          "properties": {
            "method": {"type": "keyword"},
            "route": {"type": "keyword"},
            "status_code": {"type": "integer"},
            "duration_ms": {"type": "float"}
          }
        }
      }
    }
  }
}'
echo "Elasticsearch policy and template applied"

wait_for "$KIBANA_URL/api/status" '"overall":{"level":"available"'

send POST "$KIBANA_URL/api/data_views/data_view" '{
  "override": true,
  "data_view": {
    "id": "vantage-logs",
    "name": "vantage-logs",
    "title": "vantage-logs-*",
    "timeFieldName": "@timestamp"
  }
}'
saved_search vantage-errors "Vantage: Errors" "level:error"
saved_search vantage-slow-requests "Vantage: Slow requests" "http.duration_ms > 500"
saved_search vantage-by-trace "Vantage: By trace ID" "trace_id:*"
echo "Kibana data view and saved searches created"
