"""Optional, process-local telemetry. Never export frames, aliases or source paths."""
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from time import monotonic

enabled = os.getenv("POSEINTEL_OBSERVE") == "1"
role = "inference"
provider = None
metrics = {}

if enabled:
    import psutil
    from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, start_http_server
    from opentelemetry import trace
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

    registry = CollectorRegistry()
    buckets = (.001, .005, .01, .025, .05, .1, .25, .5, 1, 2, 5, 10, 30)
    for key, kind, labels in (
        ("frame_drops", Counter, ["reason"]), ("retries", Counter, ["component"]),
        ("queue_depth", Gauge, []), ("outbox_pending", Gauge, []),
        ("frame_seconds", Histogram, []), ("prediction_seconds", Histogram, []),
        ("http_seconds", Histogram, ["route", "status"]),
        ("worker_fenced", Counter, []), ("worker_active", Gauge, []),
    ):
        metrics[key] = kind("pose_" + key, key.replace("_", " "), labels, registry=registry,
                            **({"buckets": buckets} if kind is Histogram else {}))
    proc = psutil.Process()
    Gauge("pose_rss_bytes", "Resident memory", registry=registry).set_function(
        lambda: proc.memory_info().rss)

    def cpu():
        times = proc.cpu_times()
        return times.user + times.system

    Gauge("pose_cpu_seconds", "Process CPU time", registry=registry).set_function(cpu)


def start(name, port):
    global role, provider
    role = name
    if not enabled or provider is not None:
        return
    provider = TracerProvider(resource=Resource.create({"service.name": "pose-" + role}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(
        endpoint=os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "http://127.0.0.1:4318/v1/traces"),
        timeout=2), schedule_delay_millis=1000))
    trace.set_tracer_provider(provider)
    start_http_server(port, addr=os.getenv("POSEINTEL_METRICS_BIND", "127.0.0.1"), registry=registry)


def count(key, amount=1, *labels):
    if enabled:
        metric = metrics[key]
        (metric.labels(*labels) if labels else metric).inc(amount)


def log(event, **fields):
    item = dict(at=datetime.now(timezone.utc).isoformat(), service=role, event=event, **fields)
    if enabled:
        ctx = trace.get_current_span().get_span_context()
        if ctx.is_valid:
            item.update(traceId=f"{ctx.trace_id:032x}", spanId=f"{ctx.span_id:016x}")
    print(json.dumps(item), flush=True)


def carrier():
    headers = {}
    if enabled:
        TraceContextTextMapPropagator().inject(headers)
    return headers


@contextmanager
def span(name, headers=None):
    if not enabled:
        yield None
        return
    parent = TraceContextTextMapPropagator().extract(headers) if headers else None
    with trace.get_tracer("pose").start_as_current_span(
            name, context=parent, record_exception=False, set_status_on_exception=False) as current:
        try:
            yield current
        except Exception:
            current.set_status(trace.StatusCode.ERROR)
            log("operation_failed", operation=name)
            raise


def predict(engine, image):
    if not enabled:
        return engine.predict(image), {}
    with span("frame.predict"), metrics["prediction_seconds"].time():
        result = engine.predict(image)
        log("prediction", observations=len(result))
        return result, carrier()


async def http(request, call_next):
    started = monotonic()
    status = 500
    with span("inference.http", request.headers) as current:
        try:
            response = await call_next(request)
            status = response.status_code
            if enabled:
                response.headers["X-Trace-Id"] = f"{current.get_span_context().trace_id:032x}"
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            if enabled:
                current.update_name("HTTP " + route)
                current.set_attribute("http.response.status_code", status)
                if status >= 500:
                    current.set_status(trace.StatusCode.ERROR)
                metrics["http_seconds"].labels(route, str(status)).observe(monotonic()-started)
                log("http", route=route, status=status, method=request.method)
