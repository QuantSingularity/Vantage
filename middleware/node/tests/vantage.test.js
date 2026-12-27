"use strict";

const { VantageConfig } = require("../src/config");
const { getMetrics } = require("../src/metrics");

describe("VantageConfig", () => {
  test("uses defaults when no opts provided", () => {
    delete process.env.VANTAGE_SERVICE_NAME;
    const cfg = new VantageConfig();
    expect(cfg.serviceName).toBe("unknown-service");
    expect(cfg.environment).toBe("development");
    expect(cfg.sampleRate).toBe(1.0);
    expect(cfg.logFormat).toBe("json");
  });

  test("reads from constructor options", () => {
    const cfg = new VantageConfig({
      serviceName: "payments",
      environment: "production",
      sampleRate: 0.5,
    });
    expect(cfg.serviceName).toBe("payments");
    expect(cfg.environment).toBe("production");
    expect(cfg.sampleRate).toBe(0.5);
  });

  test("reads from environment variables", () => {
    process.env.VANTAGE_SERVICE_NAME = "env-svc";
    process.env.VANTAGE_ENVIRONMENT = "staging";
    process.env.VANTAGE_TRACE_SAMPLE_RATE = "0.1";
    const cfg = VantageConfig.fromEnv();
    expect(cfg.serviceName).toBe("env-svc");
    expect(cfg.environment).toBe("staging");
    expect(cfg.sampleRate).toBe(0.1);
    delete process.env.VANTAGE_SERVICE_NAME;
    delete process.env.VANTAGE_ENVIRONMENT;
    delete process.env.VANTAGE_TRACE_SAMPLE_RATE;
  });
});

describe("Metrics", () => {
  test("getMetrics returns all metric objects", () => {
    const m = getMetrics();
    expect(m.httpRequestsTotal).toBeDefined();
    expect(m.httpRequestDuration).toBeDefined();
    expect(m.httpRequestsInFlight).toBeDefined();
    expect(m.dbQueryDuration).toBeDefined();
    expect(m.businessEventsTotal).toBeDefined();
    expect(typeof m.trackBusinessEvent).toBe("function");
  });

  test("trackBusinessEvent increments counter without throwing", () => {
    const { trackBusinessEvent } = getMetrics();
    expect(() => {
      trackBusinessEvent("test_event", "test-svc", "success", 99.99, "amount");
    }).not.toThrow();
  });

  test("trackBusinessEvent handles null value", () => {
    const { trackBusinessEvent } = getMetrics();
    expect(() => {
      trackBusinessEvent("no_value_event", "test-svc", "success", null);
    }).not.toThrow();
  });
});

describe("Vantage Express instrumentation", () => {
  test("instrument adds /metrics and /health routes", () => {
    const express = require("express");
    const { Vantage } = require("../src/vantage");
    const app = express();
    const vantage = new Vantage({ serviceName: "test-svc", logFormat: "text" });
    vantage.instrument(app);

    const routes = (app._router ?? app.router).stack
      .filter((l) => l.route)
      .map((l) => l.route.path);

    expect(routes).toContain("/metrics");
    expect(routes).toContain("/health");
  });
});
