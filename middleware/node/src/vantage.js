"use strict";

const api = require("@opentelemetry/api");
const { VantageConfig } = require("./config");
const logging = require("./logger");
const { getMetrics, trackBusinessEvent } = require("./metrics");
const { requestMetrics } = require("./middleware");
const { startTracing, stopTracing } = require("./tracing");
const { _setService } = require("./db_tracer");

// Express 4 keeps its router in _router and throws on app.router.
function hasRoutes(app) {
  let router = app._router;
  if (!router) {
    try {
      router = app.router;
    } catch {
      return false;
    }
  }
  return router?.stack.some((layer) => layer.route) ?? false;
}

class Vantage {
  constructor(opts = {}) {
    this.config = new VantageConfig(opts);
    this._instrumented = new WeakSet();
    logging._init(this.config);
    this._logger = logging.getLogger("vantage");
    _setService(this.config.serviceName);
    this._setupTracing();
    this._logger.info("Vantage initialised", {
      otel_endpoint: this.config.useGrpc
        ? this.config.otelEndpoint
        : this.config.otelHttp,
    });
  }

  static fromEnv() {
    return new Vantage();
  }

  _setupTracing() {
    try {
      startTracing(this.config);
    } catch (error) {
      this._logger.warn("Tracing disabled", { error: error.message });
    }
  }

  instrument(app) {
    if (this._instrumented.has(app)) return app;
    this._instrumented.add(app);

    if (hasRoutes(app)) {
      this._logger.warn(
        "Routes registered before instrument() are not measured",
      );
    }

    app.use(requestMetrics(this.config.serviceName, this._logger));

    const { register } = getMetrics();
    app.get("/metrics", async (_req, res) => {
      try {
        res.set("Content-Type", register.contentType);
        res.end(await register.metrics());
      } catch (error) {
        res.status(500).end(error.message);
      }
    });
    app.get("/health", (_req, res) => {
      res.json({
        status: "ok",
        service: this.config.serviceName,
        version: this.config.version,
      });
    });

    this._logger.info("Express application instrumented");
    return app;
  }

  getLogger(name = "app") {
    return logging.getLogger(name);
  }

  getTracer(name) {
    return api.trace.getTracer(name ?? this.config.serviceName);
  }

  trackBusinessEvent(eventType, status, value, metricName) {
    trackBusinessEvent(
      eventType,
      this.config.serviceName,
      status,
      value,
      metricName,
    );
  }

  async shutdown() {
    try {
      await stopTracing();
    } catch (error) {
      this._logger.warn("Trace flush failed", { error: error.message });
    }
    this._logger.info("Vantage shutdown complete");
    await logging._shutdown();
  }
}

module.exports = { Vantage };
