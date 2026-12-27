import os
from dataclasses import dataclass


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class VantageConfig:
    """Settings for a Vantage instrumented service.

    An empty ``fluentd_host`` disables log forwarding and a ``metrics_port`` of 0
    disables the standalone metrics server.
    """

    service_name: str
    environment: str = "development"
    version: str = "0.1.0"
    otel_endpoint: str = "http://localhost:4317"
    otel_http: str = "http://localhost:4318"
    use_grpc: bool = True
    fluentd_host: str = ""
    fluentd_port: int = 24224
    sample_rate: float = 1.0
    metrics_port: int = 0
    log_level: str = "INFO"
    log_format: str = "json"

    def __post_init__(self) -> None:
        if not self.service_name:
            raise ValueError("service_name is required")
        if not 0.0 <= self.sample_rate <= 1.0:
            raise ValueError("sample_rate must be between 0.0 and 1.0")

    @classmethod
    def from_env(cls) -> "VantageConfig":
        service = os.getenv("VANTAGE_SERVICE_NAME")
        if not service:
            raise ValueError("VANTAGE_SERVICE_NAME environment variable is required")
        return cls(
            service_name=service,
            environment=os.getenv("VANTAGE_ENVIRONMENT", "development"),
            version=os.getenv("VANTAGE_VERSION", "0.1.0"),
            otel_endpoint=os.getenv("VANTAGE_OTEL_ENDPOINT", "http://localhost:4317"),
            otel_http=os.getenv("VANTAGE_OTEL_HTTP_ENDPOINT", "http://localhost:4318"),
            use_grpc=_env_bool("VANTAGE_USE_GRPC", True),
            fluentd_host=os.getenv("VANTAGE_FLUENTD_HOST", ""),
            fluentd_port=int(os.getenv("VANTAGE_FLUENTD_PORT", "24224")),
            sample_rate=float(os.getenv("VANTAGE_TRACE_SAMPLE_RATE", "1.0")),
            metrics_port=int(os.getenv("VANTAGE_METRICS_PORT", "0")),
            log_level=os.getenv("VANTAGE_LOG_LEVEL", "INFO"),
            log_format=os.getenv("VANTAGE_LOG_FORMAT", "json"),
        )
