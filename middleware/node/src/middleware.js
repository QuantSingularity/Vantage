"use strict";

const api = require("@opentelemetry/api");
const { getMetrics } = require("./metrics");
const { SKIP_PATHS } = require("./tracing");

const UNMATCHED = "unmatched";
const ID_SEGMENT =
  /^(\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|(?=[a-f]*\d)[0-9a-f]{8,})$/i;

// Express exposes router mount paths with real values filled in, so identifier
// segments are replaced to keep metric label cardinality bounded.
function mountPath(req) {
  const params = new Set(Object.values(req.params ?? {}));
  return req.baseUrl
    .split("/")
    .map((part) => (ID_SEGMENT.test(part) || params.has(part) ? ":id" : part))
    .join("/");
}

// A router restores req.baseUrl and req.params when it passes control on, for
// example to an app level error handler. Remember what they were for the route
// that matched. Express assigns req.params right after req.route.
const MATCH = Symbol("vantage.match");

function trackMatch(req) {
  if (req[MATCH]) return req[MATCH];

  let { route, params } = req;
  let match = null;
  Object.defineProperty(req, "route", {
    configurable: true,
    enumerable: true,
    get: () => route,
    set(value) {
      route = value;
      match = value ? { route: value, baseUrl: req.baseUrl } : null;
    },
  });
  Object.defineProperty(req, "params", {
    configurable: true,
    enumerable: true,
    get: () => params,
    set(value) {
      params = value;
      if (match && !match.params) match.params = value;
    },
  });
  req[MATCH] = () => match ?? req;
  return req[MATCH];
}

// Takes a request, or the parts of one captured when its route matched.
function routeOf(req) {
  if (!req.route) return UNMATCHED;
  const path = String(req.route.path);
  if (!req.baseUrl) return path;
  return mountPath(req) + (path === "/" ? "" : path);
}

function requestMetrics(service, logger) {
  const metrics = getMetrics();
  const inFlight = metrics.httpRequestsInFlight.labels(service);

  return (req, res, next) => {
    if (SKIP_PATHS.has(req.path)) return next();

    const start = process.hrtime.bigint();
    const context = api.context.active();
    const matched = trackMatch(req);
    inFlight.inc();

    res.once("close", () => {
      const elapsed = Number(process.hrtime.bigint() - start) / 1e9;
      const route = routeOf(matched());
      const status = res.writableFinished ? res.statusCode : 499;
      const labels = [req.method, route, service];

      inFlight.dec();
      metrics.httpRequestsTotal
        .labels(req.method, route, String(status), service)
        .inc();
      metrics.httpRequestDuration.labels(...labels).observe(elapsed);
      metrics.httpRequestSize
        .labels(...labels)
        .observe(Number(req.headers["content-length"]) || 0);
      metrics.httpResponseSize
        .labels(...labels)
        .observe(Number(res.getHeader("content-length")) || 0);

      const level = status >= 500 ? "error" : status >= 400 ? "warn" : "info";
      api.context.with(context, () =>
        logger[level](`${req.method} ${route} ${status}`, {
          "http.method": req.method,
          "http.route": route,
          "http.status_code": status,
          "http.duration_ms": Number((elapsed * 1000).toFixed(2)),
        }),
      );
    });

    return next();
  };
}

module.exports = { requestMetrics, routeOf };
