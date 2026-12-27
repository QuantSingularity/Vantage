"""Manual tracing for database calls not covered by auto-instrumentation."""

import functools
import inspect
import time
from contextlib import asynccontextmanager, contextmanager, nullcontext
from typing import Optional

from .metrics import DB_ERRORS_TOTAL, DB_QUERY_DURATION

try:
    from opentelemetry import trace
    from opentelemetry.trace import Status, StatusCode
except ImportError:
    trace = None

_service_name = "unknown"


def _set_service(name: str) -> None:
    global _service_name
    _service_name = name


class _DBSpan:
    def __init__(self, span):
        self._span = span
        self.failed = False

    def set_attribute(self, key: str, value) -> "_DBSpan":
        if self._span is not None:
            self._span.set_attribute(key, value)
        return self

    def record_exception(self, exc: BaseException) -> "_DBSpan":
        self.failed = True
        if self._span is not None:
            self._span.record_exception(exc)
            self._span.set_status(Status(StatusCode.ERROR, str(exc)))
        return self


def _start_span(operation: str, table: str, db_system: str):
    if trace is None:
        return nullcontext()
    return trace.get_tracer("vantage.db").start_as_current_span(
        f"db.{operation.lower()}",
        attributes={
            "db.system": db_system,
            "db.operation": operation,
            "db.table": table,
        },
        record_exception=False,
        set_status_on_exception=False,
    )


@contextmanager
def trace_db(
    operation: str,
    table: str = "unknown",
    service: Optional[str] = None,
    db_system: str = "postgresql",
):
    """Trace a database operation and record its latency and errors."""
    service = service or _service_name
    start = time.perf_counter()
    with _start_span(operation, table, db_system) as span:
        db_span = _DBSpan(span)
        try:
            yield db_span
        except Exception as exc:
            db_span.record_exception(exc)
            raise
        finally:
            DB_QUERY_DURATION.labels(
                operation=operation, table=table, service=service
            ).observe(time.perf_counter() - start)
            if db_span.failed:
                DB_ERRORS_TOTAL.labels(operation=operation, service=service).inc()


@asynccontextmanager
async def atrace_db(
    operation: str,
    table: str = "unknown",
    service: Optional[str] = None,
    db_system: str = "postgresql",
):
    with trace_db(operation, table, service, db_system) as span:
        yield span


def trace_query(
    operation: str = "QUERY", table: str = "unknown", db_system: str = "postgresql"
):
    """Decorator form of ``trace_db`` for sync and async functions."""

    def decorator(fn):
        if inspect.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def async_wrapper(*args, **kwargs):
                with trace_db(operation, table, db_system=db_system):
                    return await fn(*args, **kwargs)

            return async_wrapper

        @functools.wraps(fn)
        def sync_wrapper(*args, **kwargs):
            with trace_db(operation, table, db_system=db_system):
                return fn(*args, **kwargs)

        return sync_wrapper

    return decorator
