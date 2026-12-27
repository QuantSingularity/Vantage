"use strict";

const { Vantage } = require("./index");

// Created before express is required so that its routes are traced.
const vantage = Vantage.fromEnv();
const express = require("express");

const app = express();
vantage.instrument(app);
app.use(express.json());

const logger = vantage.getLogger("demo");
const tracer = vantage.getTracer();

app.get("/", (_req, res) => {
  res.json({ service: "vantage-node-demo", status: "ok" });
});

app.get("/orders/:orderId", (req, res) => {
  tracer.startActiveSpan("fetch-order", (span) => {
    span.setAttribute("order.id", req.params.orderId);
    setTimeout(() => {
      const amount = Number((Math.random() * 5000).toFixed(2));
      logger.info("Order fetched", { orderId: req.params.orderId, amount });
      vantage.trackBusinessEvent(
        "order_fetched",
        "success",
        amount,
        "order_amount",
      );
      span.end();
      res.json({ orderId: req.params.orderId, amount });
    }, Math.random() * 80);
  });
});

app.post("/payments", (req, res) => {
  const amount = Number(req.body?.amount ?? 100);
  if (!Number.isFinite(amount) || amount <= 0) {
    return res.status(400).json({ error: "amount must be a positive number" });
  }
  const success = Math.random() > 0.05;
  return setTimeout(() => {
    const status = success ? "success" : "failed";
    vantage.trackBusinessEvent(
      "payment_processed",
      status,
      amount,
      "payment_amount",
    );
    logger.info("Payment processed", { amount, status });
    if (!success) return res.status(500).json({ error: "Gateway error" });
    return res.json({ status, amount });
  }, Math.random() * 150);
});

app.get("/error", (_req, res) => {
  logger.error("Deliberate error triggered");
  res.status(500).json({ error: "Deliberate error for alert testing" });
});

const port = process.env.PORT || 3001;
const server = app.listen(port, () => {
  logger.info(`Vantage Node demo running on :${port}`);
});

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.once(signal, () => {
    server.close(async () => {
      await vantage.shutdown();
      process.exit(0);
    });
    server.closeIdleConnections();
  });
}
