"use strict";

let sdk = null;

const SKIP_PATHS = new Set(["/metrics", "/health"]);

const tracesUrl = (endpoint) => {
  let end = endpoint.length;
  while (endpoint[end - 1] === "/") end -= 1;
  const base = endpoint.slice(0, end);
  return base.endsWith("/v1/traces") ? base : `${base}/v1/traces`;
};

function createExporter(config) {
  if (config.useGrpc) {
    const {
      OTLPTraceExporter,
    } = require("@opentelemetry/exporter-trace-otlp-grpc");
    return new OTLPTraceExporter({ url: config.otelEndpoint });
  }
  const {
    OTLPTraceExporter,
  } = require("@opentelemetry/exporter-trace-otlp-http");
  return new OTLPTraceExporter({ url: tracesUrl(config.otelHttp) });
}

// Instrumentation patches modules as they are required, so this has to run
// before the application loads express or http.
function startTracing(config) {
  if (sdk) return sdk;

  const { NodeSDK } = require("@opentelemetry/sdk-node");
  const { resourceFromAttributes } = require("@opentelemetry/resources");
  const {
    ATTR_SERVICE_NAME,
    ATTR_SERVICE_VERSION,
  } = require("@opentelemetry/semantic-conventions");
  const {
    ParentBasedSampler,
    TraceIdRatioBasedSampler,
  } = require("@opentelemetry/sdk-trace");
  const {
    HttpInstrumentation,
  } = require("@opentelemetry/instrumentation-http");
  const {
    ExpressInstrumentation,
  } = require("@opentelemetry/instrumentation-express");

  sdk = new NodeSDK({
    resource: resourceFromAttributes({
      [ATTR_SERVICE_NAME]: config.serviceName,
      [ATTR_SERVICE_VERSION]: config.version,
      "deployment.environment": config.environment,
    }),
    traceExporter: createExporter(config),
    metricReaders: [],
    logRecordProcessors: [],
    sampler: new ParentBasedSampler({
      root: new TraceIdRatioBasedSampler(config.sampleRate),
    }),
    instrumentations: [
      new HttpInstrumentation({
        ignoreIncomingRequestHook: (request) =>
          SKIP_PATHS.has(request.url.split("?")[0]),
      }),
      new ExpressInstrumentation(),
    ],
  });
  sdk.start();
  return sdk;
}

async function stopTracing() {
  if (!sdk) return;
  const current = sdk;
  sdk = null;
  await current.shutdown();
}

module.exports = { startTracing, stopTracing, tracesUrl, SKIP_PATHS };
