/// <reference types="node" />

export interface VantageOptions {
  serviceName?: string;
  environment?: string;
  version?: string;
  otelEndpoint?: string;
  otelHttp?: string;
  useGrpc?: boolean;
  fluentdHost?: string;
  fluentdPort?: number;
  sampleRate?: number;
  logLevel?: "debug" | "info" | "warn" | "error";
  logFormat?: "json" | "text";
}

export interface Logger {
  debug(message: string, meta?: Record<string, unknown>): void;
  info(message: string, meta?: Record<string, unknown>): void;
  warn(message: string, meta?: Record<string, unknown>): void;
  error(message: string, meta?: Record<string, unknown>): void;
}

export interface Tracer {
  startSpan(name: string, options?: unknown): Span;
  startActiveSpan<T>(name: string, fn: (span: Span) => T): T;
}

export interface Span {
  setAttribute(key: string, value: string | number | boolean): this;
  addEvent(name: string, attributes?: Record<string, unknown>): this;
  recordException(error: Error): this;
  end(): void;
}

export interface Metrics {
  httpRequestsTotal: unknown;
  httpRequestDuration: unknown;
  httpRequestsInFlight: unknown;
  httpRequestSize: unknown;
  httpResponseSize: unknown;
  dbQueryDuration: unknown;
  dbErrorsTotal: unknown;
  businessEventsTotal: unknown;
  trackBusinessEvent(
    eventType: string,
    service: string,
    status?: string,
    value?: number,
    metricName?: string,
  ): void;
  register: unknown;
}

export declare class VantageConfig {
  constructor(opts?: VantageOptions);
  static fromEnv(): VantageConfig;
  serviceName: string;
  environment: string;
  version: string;
  otelEndpoint: string;
  otelHttp: string;
  useGrpc: boolean;
  fluentdHost: string;
  fluentdPort: number;
  sampleRate: number;
  logLevel: string;
  logFormat: string;
}

export declare class Vantage {
  constructor(opts?: VantageOptions);
  static fromEnv(): Vantage;
  config: VantageConfig;

  instrument(app: unknown): unknown;
  getLogger(name?: string): Logger;
  getTracer(name?: string): Tracer;
  trackBusinessEvent(
    eventType: string,
    status?: string,
    value?: number,
    metricName?: string,
  ): void;
  shutdown(): Promise<void>;
}

export declare function getLogger(name?: string): Logger;
export declare function getMetrics(): Metrics;

export interface TraceDbOptions {
  dbSystem?: string;
  service?: string;
}

export declare function traceDb<T>(
  operation: string,
  table: string,
  fn: (span: Span) => Promise<T> | T,
  opts?: TraceDbOptions,
): Promise<T>;

export declare function traceDbFn(
  operation: string,
  table: string,
  opts?: TraceDbOptions,
): <A extends unknown[], R>(
  fn: (...args: A) => R,
) => (...args: A) => Promise<Awaited<R>>;
