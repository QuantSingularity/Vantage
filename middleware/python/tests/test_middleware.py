"""
Unit tests for vantage-py middleware.
No running infrastructure required.
"""

import json
import logging

import pytest


def test_config_defaults():
    from vantage_py.config import VantageConfig

    cfg = VantageConfig(service_name="test-svc")
    assert cfg.service_name == "test-svc"
    assert cfg.environment == "development"
    assert cfg.sample_rate == 1.0
    assert cfg.log_format == "json"
    assert cfg.fluentd_port == 24224


def test_config_from_env(monkeypatch):
    monkeypatch.setenv("VANTAGE_SERVICE_NAME", "env-svc")
    monkeypatch.setenv("VANTAGE_ENVIRONMENT", "staging")
    monkeypatch.setenv("VANTAGE_TRACE_SAMPLE_RATE", "0.1")
    from vantage_py.config import VantageConfig

    cfg = VantageConfig.from_env()
    assert cfg.service_name == "env-svc"
    assert cfg.environment == "staging"
    assert cfg.sample_rate == 0.1


def test_config_from_env_missing_service(monkeypatch):
    monkeypatch.delenv("VANTAGE_SERVICE_NAME", raising=False)
    from vantage_py.config import VantageConfig

    with pytest.raises(ValueError, match="VANTAGE_SERVICE_NAME"):
        VantageConfig.from_env()


def test_vantage_init_no_otel():
    """Vantage should initialise without crashing even if OTel endpoints unreachable."""
    from vantage_py import Vantage

    v = Vantage(
        service_name="test",
        environment="test",
        otel_endpoint="http://localhost:19999",  # nothing there
        log_format="text",
    )
    assert v.config.service_name == "test"


def test_logger_returns_logger():
    from vantage_py import Vantage, get_logger

    Vantage(service_name="log-test", log_format="text")
    logger = get_logger("my.module")
    assert isinstance(logger, logging.Logger)


def test_json_formatter_output():
    from vantage_py.logger import VantageFormatter

    fmt = VantageFormatter("svc", "dev", "1.0.0")
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname="test.py",
        lineno=1,
        msg="hello world",
        args=(),
        exc_info=None,
    )
    output = fmt.format(record)
    parsed = json.loads(output)
    assert parsed["message"] == "hello world"
    assert parsed["service"] == "svc"
    assert parsed["environment"] == "dev"
    assert parsed["level"] == "info"
    assert "@timestamp" in parsed


def test_business_event_counter():
    from vantage_py.metrics import BUSINESS_EVENTS_TOTAL, track_business_event

    before = BUSINESS_EVENTS_TOTAL.labels(
        event_type="test_evt", service="test", status="success"
    )._value.get()
    track_business_event("test_evt", service="test", status="success", value=100.0)
    after = BUSINESS_EVENTS_TOTAL.labels(
        event_type="test_evt", service="test", status="success"
    )._value.get()
    assert after == before + 1


def test_tracer_noop_without_otel():
    """get_tracer() should return a no-op tracer gracefully."""
    from vantage_py.core import _NoopTracer

    tracer = _NoopTracer()
    with tracer.start_as_current_span("test-span") as span:
        span.set_attribute("key", "value")  # should not raise


def test_fastapi_instrumentation():
    """Instrument a minimal FastAPI app and verify /metrics route is added."""
    try:
        from fastapi import FastAPI
        from vantage_py import Vantage

        app = FastAPI()

        @app.get("/ping")
        def ping():
            return {"pong": True}

        v = Vantage(service_name="fastapi-test", log_format="text")
        v.instrument(app)

        # /metrics route should now exist
        routes = [r.path for r in app.routes]
        assert "/metrics" in routes
    except ImportError:
        pytest.skip("FastAPI not installed")
