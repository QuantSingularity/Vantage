"""Vantage: traces, structured logs and metrics for Python services."""

from .config import VantageConfig
from .core import Vantage
from .db_tracer import atrace_db, trace_db, trace_query
from .logger import get_logger
from .metrics import track_business_event

__all__ = [
    "Vantage",
    "VantageConfig",
    "get_logger",
    "track_business_event",
    "trace_db",
    "atrace_db",
    "trace_query",
]
__version__ = "0.1.0"
