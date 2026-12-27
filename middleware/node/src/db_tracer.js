"use strict";

const api = require("@opentelemetry/api");
const { getMetrics } = require("./metrics");

let serviceName = "unknown";

function setService(name) {
  serviceName = name;
}

async function traceDb(operation, table, fn, opts = {}) {
  const { dbSystem = "postgresql", service = serviceName } = opts;
  const metrics = getMetrics();
  const start = process.hrtime.bigint();
  const attributes = {
    "db.system": dbSystem,
    "db.operation": operation,
    "db.table": table,
  };

  return api.trace
    .getTracer("vantage.db")
    .startActiveSpan(
      `db.${operation.toLowerCase()}`,
      { attributes },
      async (span) => {
        try {
          return await fn(span);
        } catch (error) {
          span.recordException(error);
          span.setStatus({
            code: api.SpanStatusCode.ERROR,
            message: error.message,
          });
          metrics.dbErrorsTotal.labels(operation, service).inc();
          throw error;
        } finally {
          metrics.dbQueryDuration
            .labels(operation, table, service)
            .observe(Number(process.hrtime.bigint() - start) / 1e9);
          span.end();
        }
      },
    );
}

function traceDbFn(operation, table, opts = {}) {
  return (fn) =>
    function traced(...args) {
      return traceDb(operation, table, () => fn.apply(this, args), opts);
    };
}

module.exports = { traceDb, traceDbFn, _setService: setService };
