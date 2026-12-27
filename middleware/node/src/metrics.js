"use strict";

const client = require("prom-client");

client.collectDefaultMetrics();

const httpLabels = ["method", "route", "service"];
const sizeBuckets = [64, 256, 1024, 4096, 16384, 65536, 262144, 1048576];

const metrics = {
  httpRequestsTotal: new client.Counter({
    name: "http_requests_total",
    help: "Total HTTP requests",
    labelNames: ["method", "route", "status", "service"],
  }),
  httpRequestDuration: new client.Histogram({
    name: "http_request_duration_seconds",
    help: "HTTP request duration in seconds",
    labelNames: httpLabels,
    buckets: [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10],
  }),
  httpRequestsInFlight: new client.Gauge({
    name: "http_requests_in_flight",
    help: "Currently active HTTP requests",
    labelNames: ["service"],
  }),
  httpRequestSize: new client.Histogram({
    name: "http_request_size_bytes",
    help: "HTTP request body size in bytes",
    labelNames: httpLabels,
    buckets: sizeBuckets,
  }),
  httpResponseSize: new client.Histogram({
    name: "http_response_size_bytes",
    help: "HTTP response body size in bytes",
    labelNames: httpLabels,
    buckets: sizeBuckets,
  }),
  dbQueryDuration: new client.Histogram({
    name: "db_query_duration_seconds",
    help: "Database query duration in seconds",
    labelNames: ["operation", "table", "service"],
    buckets: [0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1, 5],
  }),
  dbErrorsTotal: new client.Counter({
    name: "db_errors_total",
    help: "Total database errors",
    labelNames: ["operation", "service"],
  }),
  businessEventsTotal: new client.Counter({
    name: "vantage_business_events_total",
    help: "Custom business events",
    labelNames: ["event_type", "service", "status"],
  }),
  businessValue: new client.Histogram({
    name: "vantage_business_value",
    help: "Business metric value",
    labelNames: ["metric_name", "service"],
    buckets: [1, 10, 100, 1000, 10000, 100000],
  }),
};

function trackBusinessEvent(
  eventType,
  service,
  status = "success",
  value = null,
  metricName = "value",
) {
  metrics.businessEventsTotal.labels(eventType, service, status).inc();
  if (value !== null && Number.isFinite(Number(value))) {
    metrics.businessValue.labels(metricName, service).observe(Number(value));
  }
}

function getMetrics() {
  return { ...metrics, trackBusinessEvent, register: client.register };
}

module.exports = { getMetrics, trackBusinessEvent };
