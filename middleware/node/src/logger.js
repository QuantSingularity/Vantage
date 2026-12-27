"use strict";

const os = require("node:os");
const winston = require("winston");
const Transport = require("winston-transport");

const hostname = os.hostname();
const loggers = new Map();
let config = null;
let sender = null;

const vantageFormat = winston.format((info) => {
  try {
    const api = require("@opentelemetry/api");
    const context = api.trace.getActiveSpan()?.spanContext();
    if (context && api.isSpanContextValid(context)) {
      info.trace_id = context.traceId;
      info.span_id = context.spanId;
    }
  } catch {
    // tracing is optional
  }
  if (config) {
    info.service = config.serviceName;
    info.environment = config.environment;
    info.version = config.version;
  }
  info.host = hostname;
  info["@timestamp"] = new Date().toISOString();
  return info;
});

const serialisable = (info) =>
  JSON.parse(
    JSON.stringify(info, (_key, value) => {
      if (typeof value === "bigint") return value.toString();
      if (value instanceof Error) {
        return { message: value.message, stack: value.stack };
      }
      return value;
    }),
  );

class FluentdTransport extends Transport {
  constructor(client) {
    super();
    this.client = client;
  }

  log(info, callback) {
    try {
      this.client.emit("log", serialisable(info));
    } catch (error) {
      process.stderr.write(`vantage: log not forwarded: ${error.message}\n`);
    }
    callback();
  }
}

function createSender(cfg) {
  const fluent = require("fluent-logger");
  const client = fluent.createFluentSender(`vantage.${cfg.serviceName}`, {
    host: cfg.fluentdHost,
    port: cfg.fluentdPort,
    timeout: 3,
    reconnectInterval: 5000,
    messageQueueSizeLimit: 10000,
  });
  client.on("error", () => {});
  return client;
}

function options(name) {
  const json = config?.logFormat !== "text";
  const transports = [
    new winston.transports.Console({
      format: json ? winston.format.json() : winston.format.simple(),
    }),
  ];
  if (sender) transports.push(new FluentdTransport(sender));

  return {
    level: config?.logLevel ?? "info",
    format: winston.format.combine(
      winston.format.errors({ stack: true }),
      vantageFormat(),
    ),
    defaultMeta: { logger: name },
    transports,
  };
}

function closeSender() {
  if (!sender) return Promise.resolve();
  const current = sender;
  sender = null;
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, 3000);
    timer.unref();
    // end() only drains the queue when it is given a final record.
    const farewell = {
      level: "info",
      message: "Vantage log forwarding closed",
      service: config?.serviceName,
      "@timestamp": new Date().toISOString(),
    };
    current.end("log", farewell, () => {
      clearTimeout(timer);
      resolve();
    });
  });
}

function init(cfg) {
  closeSender();
  config = cfg;
  if (cfg.fluentdHost) sender = createSender(cfg);
  for (const [name, logger] of loggers) logger.configure(options(name));
}

function shutdown() {
  for (const logger of loggers.values()) {
    for (const transport of [...logger.transports]) {
      if (transport instanceof FluentdTransport) logger.remove(transport);
    }
  }
  return closeSender();
}

function getLogger(name = "vantage") {
  if (!loggers.has(name)) {
    loggers.set(name, winston.createLogger(options(name)));
  }
  return loggers.get(name);
}

module.exports = { getLogger, _init: init, _shutdown: shutdown };
