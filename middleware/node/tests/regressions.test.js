"use strict";

const net = require("node:net");
const { spawn } = require("node:child_process");
const http = require("node:http");
const path = require("node:path");
const express = require("express");
const request = require("supertest");
const { decodeMultiStream } = require("@msgpack/msgpack");
const { Vantage, VantageConfig, getMetrics, traceDb } = require("../src/index");
const { tracesUrl } = require("../src/tracing");

const quiet = { logFormat: "text" };

async function series(service) {
  const { values } = await getMetrics().httpRequestsTotal.get();
  return values.filter((v) => v.labels.service === service);
}

test("route labels keep mount prefixes and stay bounded", async () => {
  const vantage = new Vantage({ serviceName: "routes", ...quiet });
  const app = express();
  vantage.instrument(app);
  const router = express.Router();
  router.get("/users/:id", (_req, res) => res.json({}));
  router.get("/", (_req, res) => res.json({}));
  app.use("/api", router);
  app.use("/orgs/:org", router);

  for (let i = 0; i < 5; i += 1) {
    await request(app).get(`/api/users/${i}`);
    await request(app).get(`/orgs/${i}/users/${i}`);
    await request(app).get(`/missing/${i}`);
  }
  await request(app).get("/api");

  const routes = (await series("routes")).map((v) => v.labels.route).sort();
  expect(routes).toEqual([
    "/api",
    "/api/users/:id",
    "/orgs/:id/users/:id",
    "unmatched",
  ]);
  await vantage.shutdown();
});

test("errors handled outside a router keep its mount prefix", async () => {
  const vantage = new Vantage({ serviceName: "errors", ...quiet });
  const app = express();
  vantage.instrument(app);

  const router = express.Router();
  router.get("/:id", (req) => {
    throw new Error(req.params.id);
  });
  router.get("/next/fail", (_req, _res, next) => next(new Error("next")));
  app.use("/users", router);

  const members = express.Router({ mergeParams: true });
  members.get("/members", () => {
    throw new Error("members");
  });
  app.use("/teams/:team", members);

  const admin = express();
  admin.get("/jobs/:id", () => {
    throw new Error("admin");
  });
  app.use("/admin", admin);

  app.use((_error, _req, res, _next) => res.status(500).json({}));

  for (const url of [
    "/users/1",
    "/users/next/fail",
    "/teams/blue/members",
    "/admin/jobs/7",
  ]) {
    await request(app).get(url).expect(500);
  }

  const routes = (await series("errors")).map((v) => v.labels.route).sort();
  expect(routes).toEqual([
    "/admin/jobs/:id",
    "/teams/:id/members",
    "/users/:id",
    "/users/next/fail",
  ]);
  await vantage.shutdown();
});

test("log levels accept Python names and never silence errors", () => {
  const write = jest.spyOn(process.stderr, "write").mockReturnValue(true);
  const level = (logLevel) =>
    new VantageConfig({ serviceName: "levels", logLevel }).logLevel;

  expect(["WARNING", "critical", "fatal", "debug", ""].map(level)).toEqual([
    "warn",
    "error",
    "error",
    "debug",
    "info",
  ]);
  expect(write).not.toHaveBeenCalled();
  expect(["loud", "constructor"].map(level)).toEqual(["info", "info"]);
  expect(write).toHaveBeenCalledTimes(2);
  write.mockRestore();
});

test("Fluentd records carry service, timestamp, trace id and fields", async () => {
  const records = [];
  const server = net.createServer(async (socket) => {
    try {
      for await (const message of decodeMultiStream(socket)) {
        records.push(message);
      }
    } catch {
      // socket closed mid-message
    }
  });
  await new Promise((resolve) => server.listen(0, resolve));
  const vantage = new Vantage({
    serviceName: "fluent",
    fluentdHost: "127.0.0.1",
    fluentdPort: server.address().port,
  });
  const api = require("@opentelemetry/api");
  const context = api.trace.setSpanContext(api.context.active(), {
    traceId: "a".repeat(32),
    spanId: "b".repeat(16),
    traceFlags: 1,
  });
  const manager =
    new (require("@opentelemetry/context-async-hooks").AsyncLocalStorageContextManager)();
  api.context.disable();
  api.context.setGlobalContextManager(manager.enable());
  api.context.with(context, () =>
    vantage.getLogger("x").info("correlated", { orderId: "o1" }),
  );

  await vantage.shutdown();
  await new Promise((resolve) => setTimeout(resolve, 200));
  server.close();

  const [tag, , record] = records.find((r) => r[2].message === "correlated");
  expect(tag).toBe("vantage.fluent.log");
  expect(record).toMatchObject({
    service: "fluent",
    orderId: "o1",
    level: "info",
    trace_id: "a".repeat(32),
  });
  expect(record["@timestamp"]).toBeDefined();
});

test("db metrics default to the configured service name", async () => {
  new Vantage({ serviceName: "db-svc", ...quiet });
  await expect(
    traceDb("DELETE", "t", async () => {
      throw new Error("nope");
    }),
  ).rejects.toThrow("nope");
  const { values } = await getMetrics().dbErrorsTotal.get();
  expect(values.some((v) => v.labels.service === "db-svc")).toBe(true);
});

test("environment flags and HTTP trace path", () => {
  process.env.VANTAGE_USE_GRPC = "false";
  const vantage = new Vantage({ serviceName: "env", ...quiet });
  delete process.env.VANTAGE_USE_GRPC;
  expect(vantage.config.useGrpc).toBe(false);
  expect(tracesUrl("http://c:4318/")).toBe("http://c:4318/v1/traces");
});

test("express routes are traced and exported to /v1/traces", async () => {
  const hits = [];
  const collector = http.createServer((req, res) => {
    const chunks = [];
    req.on("data", (chunk) => chunks.push(chunk));
    req.on("end", () => {
      hits.push({ url: req.url, body: Buffer.concat(chunks).toString() });
      res.end("{}");
    });
  });
  await new Promise((resolve) => collector.listen(0, resolve));

  const script = `
    const { Vantage } = require("./src");
    const vantage = new Vantage({ serviceName: "e2e", useGrpc: false,
      otelHttp: "http://127.0.0.1:${collector.address().port}" });
    const express = require("express");
    const app = express();
    vantage.instrument(app);
    app.get("/things/:id", (_q, s) => s.json({}));
    const server = app.listen(0, () => {
      require("http").get(
        "http://127.0.0.1:" + server.address().port + "/things/1",
        (r) => r.resume().on("end", async () => {
          await vantage.shutdown();
          process.exit(0);
        }),
      );
    });
  `;
  await new Promise((resolve, reject) => {
    const child = spawn(process.execPath, ["-e", script], {
      cwd: path.join(__dirname, ".."),
    });
    child.on("exit", (code) => (code ? reject(new Error(code)) : resolve()));
  });
  collector.close();

  expect(hits.map((h) => h.url)).toContain("/v1/traces");
  const body = hits.map((h) => h.body).join("");
  expect(body).toContain("instrumentation-express");
  expect(body).toContain("GET /things/:id");
});
