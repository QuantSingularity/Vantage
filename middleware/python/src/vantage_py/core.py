"""Wires tracing, structured logging and Prometheus metrics into one object."""

from contextlib import contextmanager
from dataclasses import asdict
from importlib.util import find_spec
from typing import Any, Optional

from prometheus_client import start_http_server

from . import db_tracer, logger, metrics
from .config import VantageConfig
from .middleware import VantageMiddleware, add_asgi_routes, instrument_flask

try:
    from opentelemetry import trace
    from opentelemetry.sdk.resources import SERVICE_NAME, SERVICE_VERSION, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
except ImportError:
    trace = None


def _http_traces_url(endpoint: str) -> str:
    endpoint = endpoint.rstrip("/")
    return endpoint if endpoint.endswith("/v1/traces") else f"{endpoint}/v1/traces"


def _build_exporter(cfg: VantageConfig):
    if cfg.use_grpc:
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
            OTLPSpanExporter,
        )

        return OTLPSpanExporter(
            endpoint=cfg.otel_endpoint,
            insecure=not cfg.otel_endpoint.startswith("https://"),
        )

    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    return OTLPSpanExporter(endpoint=_http_traces_url(cfg.otel_http))


class Vantage:
    """Instrument a Python service.

    ``Vantage(service_name="payments").instrument(app)`` or
    ``Vantage.from_env().instrument(app)``.
    """

    def __init__(
        self,
        service_name: str,
        environment: str = "development",
        otel_endpoint: str = "http://localhost:4317",
        version: str = "0.1.0",
        sample_rate: float = 1.0,
        fluentd_host: Optional[str] = None,
        fluentd_port: int = 24224,
        log_level: str = "INFO",
        log_format: str = "json",
        metrics_port: Optional[int] = None,
        otel_http: str = "http://localhost:4318",
        use_grpc: bool = True,
    ):
        self.config = VantageConfig(
            service_name=service_name,
            environment=environment,
            version=version,
            otel_endpoint=otel_endpoint,
            otel_http=otel_http,
            use_grpc=use_grpc,
            fluentd_host=fluentd_host or "",
            fluentd_port=fluentd_port,
            sample_rate=sample_rate,
            log_level=log_level,
            log_format=log_format,
            metrics_port=metrics_port or 0,
        )
        self._tracer_provider: Optional[Any] = None
        self._setup()

    @classmethod
    def from_env(cls) -> "Vantage":
        return cls(**asdict(VantageConfig.from_env()))

    def _setup(self) -> None:
        cfg = self.config
        logger._init(cfg)
        db_tracer._set_service(cfg.service_name)
        self._logger = logger.get_logger("vantage")

        if trace is None:
            self._logger.warning("Tracing disabled, install vantage-py[tracing]")
        else:
            self._setup_tracing()

        if cfg.metrics_port:
            try:
                start_http_server(cfg.metrics_port)
            except OSError as error:
                self._logger.warning("Metrics server not started: %s", error)

        self._logger.info(
            "Vantage initialised",
            extra={"tracing": trace is not None, "otel_endpoint": cfg.otel_endpoint},
        )

    def _setup_tracing(self) -> None:
        if isinstance(trace.get_tracer_provider(), TracerProvider):
            return
        cfg = self.config
        provider = TracerProvider(
            resource=Resource.create(
                {
                    SERVICE_NAME: cfg.service_name,
                    SERVICE_VERSION: cfg.version,
                    "deployment.environment": cfg.environment,
                }
            ),
            sampler=ParentBased(TraceIdRatioBased(cfg.sample_rate)),
        )
        try:
            provider.add_span_processor(BatchSpanProcessor(_build_exporter(cfg)))
        except ImportError as error:
            self._logger.warning("OTLP exporter unavailable: %s", error)
        trace.set_tracer_provider(provider)
        self._tracer_provider = provider

    def instrument(self, app: Any, db_engine: Any = None) -> Any:
        """Instrument a FastAPI, Starlette or Flask app and return it."""
        cfg = self.config
        if getattr(app, "_vantage_instrumented", False):
            return app

        kinds = {base.__name__ for base in type(app).__mro__}
        if "Flask" in kinds:
            self._instrument_flask(app)
        elif "Starlette" in kinds:
            self._instrument_asgi(app, "FastAPI" in kinds)
        else:
            raise TypeError(f"Unsupported application type: {type(app).__name__}")
        app._vantage_instrumented = True

        self._instrument_clients(db_engine)
        self._logger.info("Application instrumented: %s", cfg.service_name)
        return app

    def _instrument_asgi(self, app: Any, is_fastapi: bool) -> None:
        cfg = self.config
        app.add_middleware(
            VantageMiddleware,
            service=cfg.service_name,
            logger=self._logger,
            routes=app.routes,
        )
        add_asgi_routes(app, cfg.service_name, cfg.version)
        if trace is None:
            return
        try:
            if is_fastapi:
                from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

                FastAPIInstrumentor.instrument_app(app, excluded_urls="metrics,health")
            else:
                from opentelemetry.instrumentation.asgi import OpenTelemetryMiddleware

                app.add_middleware(
                    OpenTelemetryMiddleware, excluded_urls="metrics,health"
                )
        except ImportError as error:
            self._logger.warning("Request tracing unavailable: %s", error)

    def _instrument_flask(self, app: Any) -> None:
        cfg = self.config
        if trace is not None:
            try:
                from opentelemetry.instrumentation.flask import FlaskInstrumentor

                FlaskInstrumentor().instrument_app(app, excluded_urls="metrics,health")
            except ImportError as error:
                self._logger.warning("Request tracing unavailable: %s", error)
        instrument_flask(app, cfg.service_name, cfg.version, self._logger)

    def _instrument_clients(self, db_engine: Any) -> None:
        if db_engine is not None:
            try:
                from opentelemetry.instrumentation.sqlalchemy import (
                    SQLAlchemyInstrumentor,
                )

                SQLAlchemyInstrumentor().instrument(
                    engine=getattr(db_engine, "sync_engine", db_engine)
                )
            except ImportError as error:
                self._logger.warning("SQLAlchemy tracing unavailable: %s", error)
        if find_spec("httpx") is None:
            return
        try:
            from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

            instrumentor = HTTPXClientInstrumentor()
            if not instrumentor.is_instrumented_by_opentelemetry:
                instrumentor.instrument()
        except ImportError:
            pass

    def get_tracer(self, name: Optional[str] = None) -> Any:
        if trace is None:
            return _NoopTracer()
        return trace.get_tracer(name or self.config.service_name)

    def get_logger(self, name: str = "vantage"):
        return logger.get_logger(name)

    def track_business_event(
        self,
        event_type: str,
        status: str = "success",
        value: Optional[float] = None,
        metric_name: str = "value",
    ) -> None:
        metrics.track_business_event(
            event_type, self.config.service_name, status, value, metric_name
        )

    def shutdown(self) -> None:
        """Flush pending spans and logs."""
        if self._tracer_provider is not None:
            self._tracer_provider.shutdown()
        self._logger.info("Vantage shutdown complete")
        logger._close()


class _NoopSpan:
    def set_attribute(self, *args, **kwargs):
        pass

    def add_event(self, *args, **kwargs):
        pass

    def record_exception(self, *args, **kwargs):
        pass

    def end(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class _NoopTracer:
    @contextmanager
    def start_as_current_span(self, name, *args, **kwargs):
        yield _NoopSpan()

    def start_span(self, name, *args, **kwargs):
        return _NoopSpan()
