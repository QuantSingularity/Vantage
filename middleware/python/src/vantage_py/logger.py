"""Structured JSON logging with trace correlation and Fluentd forwarding."""

import json
import logging
import socket
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

try:
    from opentelemetry import trace
except ImportError:
    trace = None

try:
    from fluent import asynchandler
except ImportError:
    asynchandler = None

_RESERVED = set(logging.makeLogRecord({}).__dict__) | {
    "message",
    "asctime",
    "taskName",
}


class VantageFormatter(logging.Formatter):
    def __init__(self, service_name: str, environment: str, version: str):
        super().__init__()
        self.static = {
            "service": service_name,
            "environment": environment,
            "version": version,
            "host": socket.gethostname(),
        }

    def payload(self, record: logging.LogRecord) -> Dict[str, Any]:
        log: Dict[str, Any] = {
            key: value for key, value in record.__dict__.items() if key not in _RESERVED
        }
        log.update(self.static)
        # Match the level names that vantage-node writes.
        level = record.levelname.lower()
        log.update(
            {
                "@timestamp": datetime.fromtimestamp(
                    record.created, timezone.utc
                ).isoformat(),
                "level": "warn" if level == "warning" else level,
                "message": record.getMessage(),
                "logger": record.name,
                "file": f"{record.pathname}:{record.lineno}",
            }
        )
        if trace is not None:
            context = trace.get_current_span().get_span_context()
            if context.is_valid:
                log["trace_id"] = format(context.trace_id, "032x")
                log["span_id"] = format(context.span_id, "016x")
        if record.exc_info:
            log["exception"] = self.formatException(record.exc_info)
        return log

    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(self.payload(record), default=str)


class FluentFormatter(VantageFormatter):
    def format(self, record: logging.LogRecord) -> Dict[str, Any]:
        return json.loads(json.dumps(self.payload(record), default=str))


_config = None
_handlers: List[logging.Handler] = []
_loggers: Dict[str, logging.Logger] = {}


def _build_handlers(cfg) -> List[logging.Handler]:
    identity = (cfg.service_name, cfg.environment, cfg.version)
    stdout = logging.StreamHandler(sys.stdout)
    if cfg.log_format == "json":
        stdout.setFormatter(VantageFormatter(*identity))
    else:
        stdout.setFormatter(
            logging.Formatter("[%(asctime)s] %(levelname)s %(name)s - %(message)s")
        )
    handlers: List[logging.Handler] = [stdout]

    if cfg.fluentd_host and asynchandler is not None:
        forward = asynchandler.FluentHandler(
            f"vantage.{cfg.service_name}",
            host=cfg.fluentd_host,
            port=cfg.fluentd_port,
            queue_maxsize=10000,
            queue_circular=True,
        )
        forward.setFormatter(FluentFormatter(*identity))
        handlers.append(forward)
    elif cfg.fluentd_host:
        sys.stderr.write("vantage: fluent-logger is not installed, forwarding off\n")

    return handlers


def _apply(logger: logging.Logger) -> None:
    logger.handlers = list(_handlers)
    logger.setLevel(getattr(logging, _config.log_level.upper(), logging.INFO))
    logger.propagate = False


def _close() -> None:
    while _handlers:
        _handlers.pop().close()


def _init(cfg) -> None:
    global _config
    _close()
    _config = cfg
    _handlers.extend(_build_handlers(cfg))
    for logger in _loggers.values():
        _apply(logger)


def get_logger(name: Optional[str] = "vantage") -> logging.Logger:
    """Return a structured logger.

    Loggers requested before Vantage is initialised are configured at init time.
    """
    logger = logging.getLogger(name)
    if name not in _loggers:
        _loggers[name] = logger
        if _config is not None:
            _apply(logger)
    return logger
