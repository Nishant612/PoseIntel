import {
  context,
  trace,
  propagation,
  SpanKind,
  SpanStatusCode,
  Span,
  ROOT_CONTEXT,
} from "@opentelemetry/api";
import { NodeTracerProvider } from "@opentelemetry/sdk-trace-node";
import { BatchSpanProcessor } from "@opentelemetry/sdk-trace-base";
import { resourceFromAttributes } from "@opentelemetry/resources";
import { OTLPTraceExporter } from "@opentelemetry/exporter-trace-otlp-proto";
import { Registry, Counter, Gauge, Histogram } from "prom-client";
import { createServer } from "node:http";
import type { Request, Response, NextFunction } from "express";
import type Redis from "ioredis";

export const enabled = process.env.POSEINTEL_OBSERVE === "1";
export const registry = new Registry();
const registers = [registry];
const buckets = [
  0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60,
];
function histogram(name: string, labelNames: string[] = []) {
  return new Histogram({ name, help: name, labelNames, registers, buckets });
}
function gauge(name: string, labelNames: string[] = []) {
  return new Gauge({ name, help: name, labelNames, registers });
}
function counter(name: string, labelNames: string[] = []) {
  return new Counter({ name, help: name, labelNames, registers });
}
export const http = histogram("pose_http_seconds", ["route", "status"]);
export const queries = histogram("pose_query_seconds");
export const projection = histogram("pose_projection_seconds", [
  "group",
  "result",
]);
export const retries = counter("pose_retries_total", ["component"]);
export const workers = gauge("pose_workers");
export const recovery = histogram("pose_worker_reassignment_seconds");
export const lag = gauge("pose_stream_lag", ["group"]);
export const pending = gauge("pose_stream_pending", ["group"]);
export const dead = gauge("pose_dead_letters");
const cpu = gauge("pose_cpu_seconds"),
  rss = gauge("pose_rss_bytes");
let listener: ReturnType<typeof createServer> | undefined;
let service = "api",
  provider: NodeTracerProvider | undefined;
export function log(
  event: string,
  fields: Record<string, unknown> = {},
  span = trace.getActiveSpan(),
) {
  const sc = span?.spanContext();
  console.info(
    JSON.stringify({
      at: new Date().toISOString(),
      service,
      event,
      ...fields,
      ...(sc && trace.isSpanContextValid(sc)
        ? { traceId: sc.traceId, spanId: sc.spanId }
        : {}),
    }),
  );
}
export function start(role: string, port: number) {
  service = role;
  if (!enabled || provider) return;
  const exporter = new OTLPTraceExporter({
    url:
      process.env.OTEL_EXPORTER_OTLP_TRACES_ENDPOINT ||
      "http://127.0.0.1:4318/v1/traces",
    timeoutMillis: 2000,
  });
  provider = new NodeTracerProvider({
    resource: resourceFromAttributes({ "service.name": "pose-" + role }),
    spanProcessors: [
      new BatchSpanProcessor(exporter, { scheduledDelayMillis: 1000 }),
    ],
  });
  provider.register();
  const server = createServer(async (req, res) => {
    if (req.method !== "GET" || req.url !== "/metrics") {
      res.writeHead(404).end();
      return;
    }
    try {
      const usage = process.cpuUsage();
      cpu.set((usage.system + usage.user) / 1e6);
      rss.set(process.memoryUsage.rss());
      res.setHeader("Content-Type", registry.contentType);
      res.end(await registry.metrics());
    } catch {
      res.writeHead(500).end();
    }
  });
  listener = server;
  server.on("error", () => log("metrics_listener_failed", { port }));
  server.listen(port, "127.0.0.1").unref();
}
export async function shutdown() {
  if (listener) {
    listener.close();
    listener.closeAllConnections();
    listener = undefined;
  }
  await provider?.shutdown();
}
export async function flush() {
  await provider?.forceFlush();
}
export function requestTrace(req: Request, res: Response, next: NextFunction) {
  if (!enabled) return next();
  const span = trace
    .getTracer("pose")
    .startSpan(
      "HTTP",
      { kind: SpanKind.SERVER },
      propagation.extract(ROOT_CONTEXT, req.headers),
    );
  const timer = http.startTimer();
  res.setHeader("X-Trace-Id", span.spanContext().traceId);
  let done = false;
  function finish() {
    if (done) return;
    done = true;
    const status = res.writableFinished ? res.statusCode : 499;
    const route =
      typeof req.route?.path === "string"
        ? req.route.path
        : ["/health/live", "/health/ready"].includes(req.path)
          ? req.path
          : "unmatched";
    const duration = timer({ route, status: String(status) });
    span.updateName("HTTP " + route);
    span.setAttributes({
      "http.route": route,
      "http.response.status_code": status,
    });
    if (status >= 500 || status === 499)
      span.setStatus({ code: SpanStatusCode.ERROR });
    log(
      "http",
      { route, status, durationMs: Math.round(duration * 1000) },
      span,
    );
    span.end();
  }
  res.once("finish", finish);
  res.once("close", finish);
  context.with(trace.setSpan(context.active(), span), next);
}
export async function operation<T>(
  name: string,
  run: () => Promise<T>,
  parent?: string,
) {
  if (!enabled) return run();
  const ctx = parent
    ? propagation.extract(ROOT_CONTEXT, { traceparent: parent })
    : context.active();
  return trace
    .getTracer("pose")
    .startActiveSpan(name, {}, ctx, async (span: Span) => {
      try {
        return await run();
      } catch (e) {
        span.setStatus({ code: SpanStatusCode.ERROR });
        log("operation_failed", { operation: name });
        throw e;
      } finally {
        span.end();
      }
    });
}
export async function sampleStream(redis: Redis, key: string) {
  const rows = (await redis.xinfo("GROUPS", key)) as (
    string | number | null
  )[][];
  for (const row of rows) {
    const group = String(row[row.indexOf("name") + 1]);
    if (!["storage", "analytics", "alerts"].includes(group)) continue;
    pending.labels(group).set(Number(row[row.indexOf("pending") + 1]));
    const i = row.indexOf("lag");
    if (i < 0 || row[i + 1] === null) lag.remove(group);
    else lag.labels(group).set(Number(row[i + 1]));
  }
  dead.set(await redis.xlen(key + ":dead"));
}
