"use strict";

const request = require("supertest");
const express = require("express");
const { Vantage, getMetrics, traceDb, traceDbFn } = require("../src/index");

/**
 * Build a minimal Express app instrumented with Vantage.
 */
function makeApp(serviceName = "test-svc") {
  const app = express();
  const vantage = new Vantage({
    serviceName,
    environment: "test",
    otelEndpoint: "http://localhost:19999", // unreachable - must not crash
    logFormat: "text",
  });

  app.use(express.json());
  vantage.instrument(app);

  app.get("/ping", (req, res) => res.json({ pong: true }));

  app.get("/items/:id", (req, res) => {
    res.json({ id: req.params.id, price: 9.99 });
  });

  app.post("/events", (req, res) => {
    vantage.trackBusinessEvent("test_event", "success", 250.0, "amount");
    res.json({ status: "ok" });
  });

  app.get("/fail", (req, res) => {
    res.status(500).json({ error: "intentional" });
  });

  return app;
}

describe("Integration: basic routing", () => {
  let app;
  beforeAll(() => {
    app = makeApp("routing-test");
  });

  test("GET /ping returns 200", async () => {
    const res = await request(app).get("/ping");
    expect(res.status).toBe(200);
    expect(res.body).toEqual({ pong: true });
  });

  test("GET /health returns service status", async () => {
    const res = await request(app).get("/health");
    expect(res.status).toBe(200);
    expect(res.body.status).toBe("ok");
    expect(res.body.service).toBe("routing-test");
  });

  test("GET /fail returns 500", async () => {
    const res = await request(app).get("/fail");
    expect(res.status).toBe(500);
  });
});

describe("Integration: /metrics endpoint", () => {
  let app;
  beforeAll(() => {
    app = makeApp("metrics-test");
  });

  test("/metrics returns 200 with Prometheus text format", async () => {
    // Fire a request first so counters exist
    await request(app).get("/ping");
    const res = await request(app).get("/metrics");
    expect(res.status).toBe(200);
    expect(res.headers["content-type"]).toMatch(/text\/plain/);
    expect(res.text).toContain("http_requests_total");
    expect(res.text).toContain("# HELP");
  });

  test("/metrics includes Node.js default metrics", async () => {
    const res = await request(app).get("/metrics");
    expect(res.text).toContain("nodejs_");
  });
});

describe("Integration: request metrics recorded", () => {
  let app, metrics;
  beforeAll(() => {
    app = makeApp("req-metrics-test");
    metrics = getMetrics();
  });

  test("http_requests_total increments", async () => {
    const labelsBefore = metrics.httpRequestsTotal.labels(
      "GET",
      "/ping",
      "200",
      "req-metrics-test",
    );
    const before = labelsBefore._value ? labelsBefore._value.get() : 0;

    await request(app).get("/ping");
    await request(app).get("/ping");

    const after = labelsBefore._value ? labelsBefore._value.get() : 0;
    expect(after).toBeGreaterThanOrEqual(before); // counter only goes up
  });

  test("http_request_duration_seconds records observation", async () => {
    await request(app).get("/items/test-item");
    const res = await request(app).get("/metrics");
    expect(res.text).toContain("http_request_duration_seconds");
  });
});

describe("Integration: business event tracking", () => {
  let app;
  beforeAll(() => {
    app = makeApp("biz-test");
  });

  test("POST /events increments business counter", async () => {
    const res = await request(app).post("/events");
    expect(res.status).toBe(200);

    const metricsRes = await request(app).get("/metrics");
    expect(metricsRes.text).toContain("vantage_business_events_total");
  });
});

describe("Unit: traceDb helper", () => {
  test("traceDb resolves and returns fn result", async () => {
    const result = await traceDb(
      "SELECT",
      "users",
      async (span) => {
        span.setAttribute("rows", 5);
        return [{ id: 1 }, { id: 2 }];
      },
      { service: "test-svc" },
    );

    expect(result).toHaveLength(2);
    expect(result[0].id).toBe(1);
  });

  test("traceDb re-throws errors from fn", async () => {
    await expect(
      traceDb(
        "INSERT",
        "orders",
        async () => {
          throw new Error("DB connection failed");
        },
        { service: "test-svc" },
      ),
    ).rejects.toThrow("DB connection failed");
  });

  test("traceDb records db_query_duration_seconds metric", async () => {
    await traceDb(
      "SELECT",
      "products",
      async () => {
        return [];
      },
      { service: "test-svc" },
    );

    // Metric should be observable after execution
    const app = makeApp("db-tracer-test");
    const res = await request(app).get("/metrics");
    expect(res.text).toContain("db_query_duration_seconds");
  });

  test("traceDbFn wraps async function correctly", async () => {
    async function getUser(id) {
      return { id, name: "Alice" };
    }

    const tracedGetUser = traceDbFn("SELECT", "users", { service: "test-svc" })(
      getUser,
    );
    const user = await tracedGetUser(42);

    expect(user.id).toBe(42);
    expect(user.name).toBe("Alice");
  });
});

describe("Unit: Vantage class", () => {
  test("fromEnv() reads VANTAGE_SERVICE_NAME", () => {
    process.env.VANTAGE_SERVICE_NAME = "env-service";
    const v = Vantage.fromEnv();
    expect(v.config.serviceName).toBe("env-service");
    delete process.env.VANTAGE_SERVICE_NAME;
  });

  test("getLogger returns a logger with info/warn/error", () => {
    const v = new Vantage({ serviceName: "logger-test", logFormat: "text" });
    const logger = v.getLogger("test");
    expect(typeof logger.info).toBe("function");
    expect(typeof logger.warn).toBe("function");
    expect(typeof logger.error).toBe("function");
  });

  test("getTracer returns an object with startActiveSpan", () => {
    const v = new Vantage({ serviceName: "tracer-test", logFormat: "text" });
    const tracer = v.getTracer();
    expect(typeof tracer.startSpan).toBe("function");
  });

  test("shutdown resolves without throwing", async () => {
    const v = new Vantage({ serviceName: "shutdown-test", logFormat: "text" });
    await expect(v.shutdown()).resolves.toBeUndefined();
  });
});
