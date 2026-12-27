"use strict";

const bool = (value, fallback) =>
  value === undefined
    ? fallback
    : ["1", "true", "yes", "on"].includes(String(value).toLowerCase());

// Python level names are accepted so that one variable configures both libraries.
const LOG_LEVELS = {
  error: "error",
  critical: "error",
  fatal: "error",
  warn: "warn",
  warning: "warn",
  info: "info",
  http: "http",
  verbose: "verbose",
  debug: "debug",
  silly: "silly",
};

function logLevel(value) {
  const name = String(value || "info").toLowerCase();
  if (Object.hasOwn(LOG_LEVELS, name)) return LOG_LEVELS[name];
  process.stderr.write(`vantage: unknown log level "${name}", using info\n`);
  return "info";
}

class VantageConfig {
  constructor(opts = {}) {
    const env = process.env;
    this.serviceName =
      opts.serviceName ?? env.VANTAGE_SERVICE_NAME ?? "unknown-service";
    this.environment =
      opts.environment ?? env.VANTAGE_ENVIRONMENT ?? "development";
    this.version = opts.version ?? env.VANTAGE_VERSION ?? "0.1.0";
    this.otelEndpoint =
      opts.otelEndpoint ?? env.VANTAGE_OTEL_ENDPOINT ?? "http://localhost:4317";
    this.otelHttp =
      opts.otelHttp ??
      env.VANTAGE_OTEL_HTTP_ENDPOINT ??
      "http://localhost:4318";
    this.useGrpc = opts.useGrpc ?? bool(env.VANTAGE_USE_GRPC, true);
    this.fluentdHost = opts.fluentdHost ?? env.VANTAGE_FLUENTD_HOST ?? "";
    this.fluentdPort = Number(
      opts.fluentdPort ?? env.VANTAGE_FLUENTD_PORT ?? 24224,
    );
    this.sampleRate = Number(
      opts.sampleRate ?? env.VANTAGE_TRACE_SAMPLE_RATE ?? 1,
    );
    this.logLevel = logLevel(opts.logLevel ?? env.VANTAGE_LOG_LEVEL);
    this.logFormat = opts.logFormat ?? env.VANTAGE_LOG_FORMAT ?? "json";

    if (!(this.sampleRate >= 0 && this.sampleRate <= 1)) {
      throw new RangeError("sampleRate must be between 0 and 1");
    }
  }

  static fromEnv() {
    return new VantageConfig();
  }
}

module.exports = { VantageConfig };
