# Vantage

**A self-hosted observability stack with drop-in instrumentation for Python and Node.js services.**

Vantage collects distributed traces, structured logs and metrics, and alerts on
them. It ships two middleware libraries (`vantage-py` for FastAPI, Starlette and
Flask, `vantage-node` for Express) and a stack deployable with Docker Compose or
Helm.

| Capability      | Details                                                                  |
| --------------- | ------------------------------------------------------------------------ |
| Tracing         | OpenTelemetry over OTLP, stored in Jaeger                                |
| Logging         | JSON logs with trace IDs, forwarded by Fluentd to Elasticsearch          |
| Metrics         | Prometheus `/metrics` endpoint added to every instrumented app           |
| Dashboards      | Provisioned Grafana dashboards and Kibana saved searches                 |
| Alerting        | Prometheus rules routed through Alertmanager to Slack and email          |
| Instrumentation | One `instrument(app)` call, plus helpers for databases and custom events |
| Security        | Localhost binding by default, optional TLS and authentication gateway    |
| Deployment      | Docker Compose for one host, Helm chart for Kubernetes                   |

## Contents

- [Architecture](#architecture)
- [Quick Start](#quick-start)
- [Instrument a Service](#instrument-a-service)
- [Configuration](#configuration)
- [Security](#security)
- [API Reference](#api-reference)
- [Alerts](#alerts)
- [Kubernetes](#kubernetes)
- [Component Versions](#component-versions)
- [Development](#development)
- [CI/CD](#cicd)
- [License](#license)

---

## Architecture

```mermaid
flowchart TB
    app(["<b>Your services</b><br/>Python and Node.js"])

    subgraph ingest["Ingest"]
        collector["<b>OTel Collector</b><br/>OTLP gRPC and HTTP"]
        fluentd["<b>Fluentd</b><br/>forward and HTTP"]
    end

    exporters[["<b>Exporters</b><br/>node, Elasticsearch<br/>optional Kafka, PostgreSQL, Redis"]]

    subgraph storage["Storage"]
        jaeger[("<b>Jaeger</b><br/>traces")]
        es[("<b>Elasticsearch</b><br/>logs")]
        prom[("<b>Prometheus</b><br/>metrics and rules")]
    end

    kibana["<b>Kibana</b>"]
    grafana["<b>Grafana</b>"]
    am["<b>Alertmanager</b>"]

    notify(["Slack and email"])

    app -- "traces" --> collector
    app -- "logs" --> fluentd
    app -- "scraped /metrics" --> prom
    exporters -- "scraped" --> prom
    collector --> jaeger
    fluentd --> es
    es --> kibana
    es --> grafana
    jaeger --> grafana
    prom --> grafana
    prom -- "alerts" --> am
    am --> notify
```

### Components

| Component               | Version         | Role                                                 |
| ----------------------- | --------------- | ---------------------------------------------------- |
| OpenTelemetry Collector | 0.166.0         | Receives OTLP, batches and forwards traces           |
| Jaeger                  | 2.20.0          | Trace storage (Badger, 7 days) and trace UI          |
| Fluentd                 | `infra/fluentd` | Receives logs and writes daily indices               |
| Elasticsearch           | 8.19.26         | Log storage, 30 day retention                        |
| Kibana                  | 8.19.26         | Log search                                           |
| Prometheus              | 3.13.7          | Scraping, storage (15 days) and alert rules          |
| Alertmanager            | 0.35.1          | Alert grouping and routing                           |
| Grafana                 | 12.4.17         | Dashboards over Prometheus, Jaeger and Elasticsearch |
| Node exporter           | 1.13.1          | Host disk and system metrics                         |
| Elasticsearch exporter  | 1.11.0          | Elasticsearch metrics                                |
| Kafka exporter          | 1.10.0          | Optional, `kafka` profile                            |
| PostgreSQL exporter     | 0.21.1          | Optional, `postgres` profile                         |
| Redis exporter          | 1.98.0          | Optional, `redis` profile                            |
| Caddy gateway           | 2.11.2          | Optional TLS and authentication overlay              |

---

## Quick Start

Requires Docker with Compose 2.24 or newer and about 6 GB of free memory.

```bash
make up
make smoke
```

`make up` creates `.env` and generates a random value for every password.
`make smoke` sends traffic to the demo services and checks that metrics, traces,
logs, dashboards and saved searches are all working.

| Service      | URL                    | Login     |
| ------------ | ---------------------- | --------- |
| Grafana      | http://localhost:3000  | `admin`   |
| Kibana       | http://localhost:5601  | `elastic` |
| Jaeger       | http://localhost:16686 | none      |
| Prometheus   | http://localhost:9090  | none      |
| Alertmanager | http://localhost:9093  | none      |
| Python demo  | http://localhost:8080  | none      |
| Node demo    | http://localhost:3001  | none      |

Passwords are in `.env`. Ports bind to `127.0.0.1`.

| Ingestion endpoint | Address               |
| ------------------ | --------------------- |
| OTLP gRPC          | `localhost:4317`      |
| OTLP HTTP          | http://localhost:4318 |
| Fluentd forward    | `localhost:24224`     |
| Fluentd HTTP       | http://localhost:9880 |
| Elasticsearch      | http://localhost:9200 |

| Command               | Purpose                                          |
| --------------------- | ------------------------------------------------ |
| `make up`             | Build and start the stack                        |
| `make up-secure`      | Start with the TLS and authentication gateway    |
| `make smoke`          | End to end checks against a running stack        |
| `make trigger-alerts` | Send errors and slow requests to the Python demo |
| `make ps`             | Show container status                            |
| `make logs`           | Follow all logs, or `make logs-<service>`        |
| `make bootstrap`      | Rerun the Elasticsearch and Kibana setup         |
| `make down`           | Stop the stack, keep data                        |
| `make down-v`         | Stop the stack and delete data volumes           |
| `./start.sh`          | `make up` followed by a list of URLs             |

`make down` and `make down-v` load only the base Compose file. To stop a stack
started with `make up-secure`, run:

```bash
docker compose -f docker-compose.yml -f docker-compose.secure.yml down
```

---

## Instrument a Service

The packages are installed from this repository:

```bash
pip install "./middleware/python[all]"
npm install ./middleware/node
```

Python (3.10 or newer):

```python
from fastapi import FastAPI
from vantage_py import Vantage

app = FastAPI()
Vantage(service_name="payments", fluentd_host="localhost").instrument(app)
```

The Python constructor uses only the arguments you pass. To configure the
library from `VANTAGE_*` variables, use `Vantage.from_env().instrument(app)`,
which requires `VANTAGE_SERVICE_NAME`.

Node.js (22.15 or newer). Create `Vantage` before requiring `express`, otherwise
Express spans are not recorded:

```js
const { Vantage } = require("vantage-node");
const vantage = new Vantage({
  serviceName: "payments",
  fluentdHost: "localhost",
});

const express = require("express");
const app = express();
vantage.instrument(app);
```

To keep imports untouched, preload instead: `node -r vantage-node/register app.js`.

Call `instrument` before declaring routes. To have Prometheus scrape your
service, add it to `infra/prometheus/targets/`:

```yaml
- targets: ["host.docker.internal:8000"]
  labels:
    job: payments
```

On Linux, `host.docker.internal` needs an `extra_hosts` entry
(`host.docker.internal:host-gateway`) on the `prometheus` service. A service in
the same Compose network is addressed by its service name.

### Custom Telemetry

| Purpose               | Python                                  | Node.js                           |
| --------------------- | --------------------------------------- | --------------------------------- |
| Structured logger     | `vantage.get_logger(name)`              | `vantage.getLogger(name)`         |
| Custom spans          | `vantage.get_tracer()`                  | `vantage.getTracer()`             |
| Time a database call  | `trace_db`, `atrace_db`, `@trace_query` | `traceDb`, `traceDbFn`            |
| Count business events | `vantage.track_business_event(...)`     | `vantage.trackBusinessEvent(...)` |
| Flush on exit         | `vantage.shutdown()`                    | `await vantage.shutdown()`        |

See the [Python](middleware/python/README.md) and
[Node.js](middleware/node/README.md) package notes for examples.

---

## Configuration

### Library Settings

Node.js reads these whenever the matching constructor option is omitted. Python
reads them through `Vantage.from_env()`.

| Variable                     | Default                 | Purpose                           |
| ---------------------------- | ----------------------- | --------------------------------- |
| `VANTAGE_SERVICE_NAME`       | required (Python)       | Service name                      |
| `VANTAGE_ENVIRONMENT`        | `development`           | Environment tag                   |
| `VANTAGE_VERSION`            | `0.1.0`                 | Version tag                       |
| `VANTAGE_OTEL_ENDPOINT`      | `http://localhost:4317` | OTLP gRPC endpoint                |
| `VANTAGE_USE_GRPC`           | `true`                  | Set `false` to use OTLP over HTTP |
| `VANTAGE_OTEL_HTTP_ENDPOINT` | `http://localhost:4318` | OTLP HTTP endpoint                |
| `VANTAGE_FLUENTD_HOST`       | empty (off)             | Fluentd host for log forwarding   |
| `VANTAGE_FLUENTD_PORT`       | `24224`                 | Fluentd port                      |
| `VANTAGE_TRACE_SAMPLE_RATE`  | `1.0`                   | Head sampling ratio               |
| `VANTAGE_LOG_LEVEL`          | `info`                  | `debug`, `info`, `warn`, `error`  |
| `VANTAGE_LOG_FORMAT`         | `json`                  | `json` or `text`                  |
| `VANTAGE_METRICS_PORT`       | `0` (off)               | Python only: extra metrics server |

Without a service name, Node.js reports as `unknown-service`. Both libraries
also accept `warning` and `critical` as level names; Node.js treats `critical` as
`error`.

### Stack Settings

Set in `.env`, which `make up` creates from [.env.example](.env.example).

| Variable              | Default                      | Purpose                                      |
| --------------------- | ---------------------------- | -------------------------------------------- |
| `VANTAGE_ENVIRONMENT` | `development`                | Environment tag for the collector and demos  |
| `BIND_ADDRESS`        | `127.0.0.1`                  | Interface that published ports bind to       |
| `GRAFANA_PASSWORD`    | generated                    | Grafana `admin` login                        |
| `ELASTIC_PASSWORD`    | generated                    | `elastic` login for Kibana and Elasticsearch |
| `KIBANA_PASSWORD`     | generated                    | Kibana service account                       |
| `FLUENTD_PASSWORD`    | generated                    | Fluentd service account                      |
| `MONITOR_PASSWORD`    | generated                    | Read only monitoring account                 |
| `GATEWAY_PASSWORD`    | generated                    | `vantage` login on the gateway               |
| `GATEWAY_HOST`        | `localhost`                  | Public hostname served by the gateway        |
| `SLACK_WEBHOOK_URL`   | empty                        | Enables Slack notifications                  |
| `ALERT_EMAIL`         | empty                        | Email recipient for critical alerts          |
| `SMTP_PASSWORD`       | empty                        | Required with `ALERT_EMAIL` to send email    |
| `SMTP_FROM`           | `vantage-alerts@example.com` | Sender and SMTP username                     |
| `SMTP_SMARTHOST`      | `smtp.gmail.com:587`         | SMTP server                                  |
| `KAFKA_BROKER`        | `kafka:29092`                | Target for the Kafka exporter                |
| `POSTGRES_DSN`        | empty                        | Target for the PostgreSQL exporter           |
| `REDIS_ADDR`          | `redis://redis:6379`         | Target for the Redis exporter                |

Grafana and Elasticsearch store their passwords on first start, so changing them
in `.env` later does not update existing data volumes.

---

## Security

| Area            | Control                                                                           |
| --------------- | --------------------------------------------------------------------------------- |
| Network         | Published ports bind to `127.0.0.1` by default                                    |
| Elasticsearch   | Authentication required, separate Kibana, Fluentd and read only accounts          |
| Passwords       | Generated per installation, none committed                                        |
| Gateway         | HTTPS for every UI and OTLP, basic authentication where a tool has no login       |
| Internal        | Traffic between containers is unencrypted on the private network                  |
| Unauthenticated | Without the gateway, Jaeger, Prometheus, Alertmanager and ingestion have no login |
| Host access     | Node exporter mounts the host filesystem read only                                |
| Kubernetes      | No NetworkPolicy is included, so restrict access to the namespace in your cluster |

### TLS and Authentication

To expose the stack beyond your machine, use the gateway overlay:

```bash
make up-secure
```

It serves every UI and OTLP over HTTPS, requires the `vantage` user and
`GATEWAY_PASSWORD` for tools without their own login, and publishes no backend
port directly. Set `GATEWAY_HOST` and `BIND_ADDRESS` in `.env`. Certificates come
from Caddy's local authority; export its root with:

```bash
docker compose cp gateway:/data/caddy/pki/authorities/local/root.crt .
```

Services outside the stack send traces over OTLP HTTP:

```bash
export VANTAGE_USE_GRPC=false
export VANTAGE_OTEL_HTTP_ENDPOINT=https://your-host:4318
export OTEL_EXPORTER_OTLP_CERTIFICATE=$PWD/root.crt
export OTEL_EXPORTER_OTLP_HEADERS="authorization=Basic%20$(printf 'vantage:PASSWORD' | base64)"
```

Python services must use `Vantage.from_env()` for the `VANTAGE_*` lines to take
effect. `REQUESTS_CA_BUNDLE` and `CURL_CA_BUNDLE` override the certificate
variable in Python. If either is set, point it at a bundle that includes
`root.crt`.

Log forwarding is not exposed by the gateway.

---

## API Reference

### Endpoints Added by `instrument`

| Method | Path       | Access | Description                      |
| ------ | ---------- | ------ | -------------------------------- |
| GET    | `/metrics` | none   | Prometheus metrics               |
| GET    | `/health`  | none   | Status, service name and version |

Both are served by your application, so block them at your proxy if the service
is public.

### Demo Services

| Method | Path                               | Python | Node.js | Description                       |
| ------ | ---------------------------------- | ------ | ------- | --------------------------------- |
| GET    | `/`                                | yes    | yes     | Service banner                    |
| GET    | `/orders/{order_id}` or `:orderId` | yes    | yes     | Sample lookup with a custom span  |
| POST   | `/payments`                        | yes    | yes     | Sample payment, fails about 5%    |
| GET    | `/slow`                            | yes    | no      | Slow response for latency alerts  |
| GET    | `/error`                           | yes    | yes     | Returns an error for error alerts |

### Metrics

| Metric                          | Type      | Labels                                 |
| ------------------------------- | --------- | -------------------------------------- |
| `http_requests_total`           | counter   | `method`, `route`, `status`, `service` |
| `http_request_duration_seconds` | histogram | `method`, `route`, `service`           |
| `http_requests_in_flight`       | gauge     | `service`                              |
| `http_request_size_bytes`       | histogram | `method`, `route`, `service`           |
| `http_response_size_bytes`      | histogram | `method`, `route`, `service`           |
| `db_query_duration_seconds`     | histogram | `operation`, `table`, `service`        |
| `db_errors_total`               | counter   | `operation`, `service`                 |
| `vantage_business_events_total` | counter   | `event_type`, `service`, `status`      |
| `vantage_business_value`        | histogram | `metric_name`, `service`               |

Route labels use templates such as `/orders/{order_id}`. Requests that match no
route are labelled `unmatched`, and the Python library labels non-standard HTTP
methods `_OTHER`. In Express, router mount segments that look like identifiers
are replaced with `:id`; free-form mount parameters need `mergeParams: true` on
the router to be replaced.

Metrics are held per process. Run one worker per scrape target, because workers
that share a port each report only their own counts.

---

## Alerts

Rules live in [alerts.yml](infra/prometheus/rules/alerts.yml).

| Alert                      | Severity | Condition                                |
| -------------------------- | -------- | ---------------------------------------- |
| `ServiceDown`              | critical | Target unreachable for 1 minute          |
| `ServiceFlapping`          | warning  | More than 4 up or down changes in 10 min |
| `HighP99Latency`           | warning  | p99 above 500 ms for 5 minutes           |
| `CriticalP99Latency`       | critical | p99 above 2 s for 3 minutes              |
| `HighErrorRate`            | warning  | Route 5xx rate above 1% for 5 minutes    |
| `CriticalErrorRate`        | critical | Service 5xx rate above 5% for 3 minutes  |
| `DiskUsageHigh`            | warning  | Disk above 80% for 10 minutes            |
| `DiskUsageCritical`        | critical | Disk above 95% for 5 minutes             |
| `KafkaConsumerLagHigh`     | warning  | Lag above 10,000 for 10 minutes          |
| `KafkaConsumerLagCritical` | critical | Lag above 100,000 for 5 minutes          |
| `PostgresSlowQueries`      | warning  | Transaction open over 30 s for 5 minutes |
| `PostgresConnectionsHigh`  | warning  | Connections above 80% for 5 minutes      |

| Alerts                    | Destination                         |
| ------------------------- | ----------------------------------- |
| Critical                  | Slack `#vantage-critical` and email |
| Warnings, `platform` team | Slack `#platform-alerts`            |
| Warnings, `data` team     | Slack `#data-eng-alerts`            |
| Everything else           | Slack `#vantage-alerts`             |

`ServiceDown` suppresses `HighP99Latency` and `HighErrorRate` for the same job.
A critical latency, disk or Kafka alert suppresses its warning for the same
route, mount point or consumer group. `CriticalErrorRate` suppresses
`HighErrorRate` on every route of the job.

The stack does not run Kafka, PostgreSQL or Redis. Set `KAFKA_BROKER`,
`POSTGRES_DSN` or `REDIS_ADDR` to servers reachable from the Compose network,
then start only the exporters you need:

```bash
docker compose --profile kafka --profile postgres --profile redis up -d
```

There are no Redis or Elasticsearch specific rules. `ServiceDown` covers their
exporters.

---

## Kubernetes

Build the Fluentd image, push it, then install. One release per namespace.
Tagging a release also publishes the image to GitHub Container Registry.

```bash
docker build -t registry.example.com/vantage-fluentd:0.1.0 infra/fluentd
docker push registry.example.com/vantage-fluentd:0.1.0
make helm-install FLUENTD_IMAGE=registry.example.com/vantage-fluentd:0.1.0
```

`make helm-install` installs into the `observability` namespace. A chart
published by a release already points at the Fluentd image from that release.
GitHub Container Registry packages start out private, so make them public or
configure pull credentials in your cluster.

```bash
kubectl -n observability get secret vantage-grafana \
  -o jsonpath='{.data.GF_SECURITY_ADMIN_PASSWORD}' | base64 -d
kubectl -n observability port-forward svc/grafana 3000:3000
```

| Chart value             | Purpose                                     |
| ----------------------- | ------------------------------------------- |
| `grafana.adminPassword` | Generated on first install when empty       |
| `alerting.*`            | Slack webhook and SMTP settings             |
| `scrapeTargets`         | Extra applications for Prometheus to scrape |
| `storageClassName`      | Storage class for persistent volumes        |
| `ingress.*`             | Optional ingress for Grafana                |
| `components.*`          | Images, resources and storage sizes         |
| `nodeExporter.enabled`  | Host metrics DaemonSet                      |

The chart does not include the demo services, the gateway or the Kafka,
PostgreSQL and Redis exporters. It runs single replicas of each backend, which
suits development and small deployments, not high availability.

After editing anything under `infra/`, run `make sync-helm`.

---

## Component Versions

Jaeger is pinned to 2.20.0. Later releases remove the query API used by Grafana's
Jaeger datasource, so verify Grafana trace search before upgrading it.

---

## Development

```bash
make check
make validate
make up-ci && ALERT_SINK_URL=http://localhost:9099 make smoke
```

`make check` needs Python, Node.js, shellcheck, black and autoflake.
`make validate` needs Docker.

### Project Structure

| Path                 | Contents                                        |
| -------------------- | ----------------------------------------------- |
| `middleware/python/` | `vantage-py` package, demo service and tests    |
| `middleware/node/`   | `vantage-node` package, demo service and tests  |
| `infra/`             | Configuration for every backend and the gateway |
| `helm/`              | Kubernetes chart, with a synced copy of configs |
| `scripts/`           | Environment setup, validation and smoke tests   |
| `.github/workflows/` | CI/CD pipeline                                  |

### Testing

| Suite         | Command                                | Covers                                     |
| ------------- | -------------------------------------- | ------------------------------------------ |
| Python        | `make test-python`                     | Middleware, logging, tracing, metrics      |
| Node.js       | `make test-node`                       | Lint and tests with coverage thresholds    |
| Packages      | `make verify-packages`                 | Clean installs of both packages            |
| Configs       | `make validate`                        | Every config and the Prometheus rule tests |
| End to end    | `make smoke`                           | A running stack                            |
| Gateway       | `sh scripts/check-gateway.sh root.crt` | TLS, authentication and closed ports       |
| Documentation | `python3 scripts/check-docs.py`        | Relative links in Markdown                 |

---

## CI/CD

Everything runs from [cicd.yml](.github/workflows/cicd.yml). `ci-success` is the
single check to require in branch protection.

| Job                 | Checks                                               |
| ------------------- | ---------------------------------------------------- |
| `codeql`            | Python, JavaScript and workflow analysis             |
| `lint`              | black, autoflake and Prettier                        |
| `scripts`           | shellcheck, actionlint and version consistency       |
| `docs`              | Markdown links                                       |
| `python`            | Tests on Python 3.10 to 3.14 with 85% coverage floor |
| `node`              | Lint and tests on Node.js, Express 4 and 5           |
| `packages`          | Package installation                                 |
| `infrastructure`    | Compose, Prometheus and other config validation      |
| `helm`              | Chart lint and manifest validation                   |
| `security`          | Dependency audits, secret and misconfiguration scans |
| `dependency-review` | New dependency vulnerabilities on pull requests      |
| `images`            | Image vulnerability scans                            |
| `smoke`             | End to end test of the Compose stack                 |
| `gateway`           | TLS gateway checks                                   |
| `helm-install`      | Install and upgrade on a kind cluster                |

Pushing a `vX.Y.Z` tag checks that it matches every package version, runs the
full pipeline, then publishes the Fluentd image and Helm chart to GitHub Container
Registry and creates a GitHub release with attested packages.

| Release job      | Publishes                                           |
| ---------------- | --------------------------------------------------- |
| `release-build`  | Python and Node.js packages with build attestations |
| `artifacts`      | Fluentd image and Helm chart                        |
| `pypi`           | Python package, when enabled                        |
| `github-release` | GitHub release with the packages attached           |

PyPI publishing also needs a trusted publisher and the repository variable
`PUBLISH_PYPI=true`. The name `vantage-node` belongs to an unrelated package on
npm, so do not install it from the registry; publishing the Node package needs a
scoped name first.

---

## License

[MIT](LICENSE)
