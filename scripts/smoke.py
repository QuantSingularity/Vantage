#!/usr/bin/env python3
"""End to end checks for a running Vantage stack.

Select checks with SMOKE_CHECKS, for example SMOKE_CHECKS=metrics,traces.
The alerts and inhibition checks raise test alerts, so they only run by default
with docker-compose.ci.yml and ALERT_SINK_URL, where nothing is really notified.
"""

import base64
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

ROOT = pathlib.Path(__file__).resolve().parent.parent
DASHBOARDS = ROOT / "infra/grafana/provisioning/dashboards"


def load_env() -> None:
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        key, separator, value = line.partition("=")
        if separator and value and not line.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip())


load_env()


def url(name: str, default: str) -> str:
    return os.getenv(name, default).rstrip("/")


PYTHON = url("DEMO_PYTHON_URL", "http://localhost:8080")
NODE = url("DEMO_NODE_URL", "http://localhost:3001")
PROMETHEUS = url("PROMETHEUS_URL", "http://localhost:9090")
ALERTMANAGER = url("ALERTMANAGER_URL", "http://localhost:9093")
ALERT_SINK = url("ALERT_SINK_URL", "")
JAEGER = url("JAEGER_URL", "http://localhost:16686")
ELASTICSEARCH = url("ELASTICSEARCH_URL", "http://localhost:9200")
GRAFANA = url("GRAFANA_URL", "http://localhost:3000")
KIBANA = url("KIBANA_URL", "http://localhost:5601")
TIMEOUT = int(os.getenv("SMOKE_TIMEOUT", "300"))
SERVICES = ("demo-python", "demo-node")


def request(target: str, user: str = "", password: str = "", payload=None):
    headers = {"content-type": "application/json", "kbn-xsrf": "true"}
    if user:
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        headers["authorization"] = f"Basic {token}"
    data = None if payload is None else json.dumps(payload).encode()
    call = urllib.request.Request(target, data=data, headers=headers)
    with urllib.request.urlopen(call, timeout=10) as response:
        body = response.read()
    return json.loads(body) if body[:1] in (b"{", b"[") else body.decode()


def elastic(target: str):
    return request(target, "elastic", os.getenv("ELASTIC_PASSWORD", ""))


def grafana(path: str):
    return request(GRAFANA + path, "admin", os.getenv("GRAFANA_PASSWORD", ""))


def traffic() -> None:
    for base in (PYTHON, NODE):
        for index in range(5):
            request(f"{base}/orders/order-{index}")


def prometheus_query(expression: str) -> list:
    query = urllib.parse.quote(expression)
    return request(f"{PROMETHEUS}/api/v1/query?query={query}")["data"]["result"]


def metrics() -> bool:
    traffic()
    rows = prometheus_query("sum by (job) (http_requests_total)")
    return set(SERVICES) <= {row["metric"].get("job") for row in rows}


def traces() -> bool:
    traffic()
    return set(SERVICES) <= set(request(f"{JAEGER}/api/services")["data"] or [])


def logs() -> bool:
    traffic()
    for service in SERVICES:
        query = urllib.parse.quote(f'service:"{service}" AND _exists_:trace_id')
        if not elastic(f"{ELASTICSEARCH}/vantage-logs-*/_count?q={query}").get("count"):
            return False
    return True


def queries() -> bool:
    """Every Prometheus expression used by a dashboard must be accepted."""
    for path in DASHBOARDS.glob("*.json"):
        for panel in json.loads(path.read_text())["panels"]:
            for target in panel.get("targets", []):
                prometheus_query(target["expr"])
    return True


def dashboards() -> bool:
    found = grafana("/api/search?type=dash-db")
    if len(found) < len(list(DASHBOARDS.glob("*.json"))):
        return False
    return all(
        grafana(f"/api/datasources/uid/{uid}/health")["status"] == "OK"
        for uid in ("prometheus", "elasticsearch")
    )


def kibana() -> bool:
    found = elastic(f"{KIBANA}/api/saved_objects/_find?type=search&per_page=100")
    wanted = {"vantage-errors", "vantage-slow-requests", "vantage-by-trace"}
    return wanted <= {item["id"] for item in found["saved_objects"]}


ALERT_NAME = f"SmokeTest{uuid.uuid4().hex[:8]}"
# Kept apart from ALERT_NAME so these notifications cannot satisfy alerts().
INHIBITION_JOB = f"inhibition-{uuid.uuid4().hex[:8]}"


def alerts() -> bool:
    if not ALERT_SINK:
        raise ValueError("ALERT_SINK_URL is not set")
    alert = {
        "labels": {"alertname": ALERT_NAME, "severity": "warning"},
        "annotations": {"summary": "smoke test", "description": "smoke test"},
    }
    request(f"{ALERTMANAGER}/api/v2/alerts", payload=[alert])
    return any(ALERT_NAME in body for body in request(f"{ALERT_SINK}/"))


def inhibition() -> bool:
    """A critical alert must silence its warning, and nothing else."""

    def alert(name: str, severity: str, route: str) -> dict:
        labels = {"alertname": name, "severity": severity, "job": INHIBITION_JOB}
        return {"labels": {**labels, "route": route}}

    request(
        f"{ALERTMANAGER}/api/v2/alerts",
        payload=[
            alert("CriticalP99Latency", "critical", "/a"),
            alert("HighP99Latency", "warning", "/a"),
            alert("HighP99Latency", "warning", "/b"),
        ],
    )
    silenced = {
        (item["labels"]["alertname"], item["labels"]["route"])
        for item in request(f"{ALERTMANAGER}/api/v2/alerts")
        if item["labels"].get("job") == INHIBITION_JOB and item["status"]["inhibitedBy"]
    }
    return silenced == {("HighP99Latency", "/a")}


CHECKS = {
    check.__name__: check
    for check in (
        metrics,
        traces,
        logs,
        queries,
        dashboards,
        kibana,
        alerts,
        inhibition,
    )
}


def wait_for(name: str, deadline: float) -> bool:
    error = "condition not met"
    while True:
        try:
            if CHECKS[name]():
                print(f"PASS {name}")
                return True
        except (urllib.error.URLError, OSError, KeyError, ValueError) as failure:
            error = str(failure)
        if time.time() >= deadline:
            print(f"FAIL {name}: {error}")
            return False
        time.sleep(5)


def main() -> int:
    raising = ("alerts", "inhibition")
    defaults = [name for name in CHECKS if ALERT_SINK or name not in raising]
    selected = os.getenv("SMOKE_CHECKS", ",".join(defaults)).split(",")
    deadline = time.time() + TIMEOUT
    results = [wait_for(name.strip(), deadline) for name in selected]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
