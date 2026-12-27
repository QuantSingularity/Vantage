"""Prometheus metrics for HTTP, database and business events."""

from typing import Optional

from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "route", "status", "service"],
)

HTTP_REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "route", "service"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
)

HTTP_REQUESTS_IN_FLIGHT = Gauge(
    "http_requests_in_flight",
    "Currently active HTTP requests",
    ["service"],
)

HTTP_REQUEST_SIZE = Histogram(
    "http_request_size_bytes",
    "HTTP request body size in bytes",
    ["method", "route", "service"],
    buckets=[64, 256, 1024, 4096, 16384, 65536, 262144, 1048576],
)

HTTP_RESPONSE_SIZE = Histogram(
    "http_response_size_bytes",
    "HTTP response body size in bytes",
    ["method", "route", "service"],
    buckets=[64, 256, 1024, 4096, 16384, 65536, 262144, 1048576],
)

DB_QUERY_DURATION = Histogram(
    "db_query_duration_seconds",
    "Database query duration in seconds",
    ["operation", "table", "service"],
    buckets=[0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0, 5.0],
)

DB_ERRORS_TOTAL = Counter(
    "db_errors_total",
    "Total database errors",
    ["operation", "service"],
)

BUSINESS_EVENTS_TOTAL = Counter(
    "vantage_business_events_total",
    "Custom business events",
    ["event_type", "service", "status"],
)

BUSINESS_VALUE = Histogram(
    "vantage_business_value",
    "Business metric value (e.g. transaction amount)",
    ["metric_name", "service"],
    buckets=[1, 10, 100, 1000, 10000, 100000],
)


def track_business_event(
    event_type: str,
    service: str = "unknown",
    status: str = "success",
    value: Optional[float] = None,
    metric_name: str = "value",
) -> None:
    """Count a business event and optionally observe its numeric value."""
    BUSINESS_EVENTS_TOTAL.labels(
        event_type=event_type,
        service=service,
        status=status,
    ).inc()

    if value is not None:
        BUSINESS_VALUE.labels(
            metric_name=metric_name,
            service=service,
        ).observe(value)
