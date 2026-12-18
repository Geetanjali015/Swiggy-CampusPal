"""Sentry error reporting and OpenTelemetry tracing/metrics.

Both are off unless configured (SENTRY_DSN; OTEL_ENABLED + the standard
OTEL_EXPORTER_OTLP_* variables), so local development needs neither.
Nothing here records request bodies, tokens or payment details.
"""
from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from time import perf_counter

from app.core.config import get_settings
from app.core.logging import redact

log = logging.getLogger("campal.observability")

_meter = None
_counters: dict = {}
_histograms: dict = {}

SENSITIVE_KEYS = {"authorization", "cookie", "password", "token", "access_token", "refresh_token",
                  "secret", "reference", "upi", "phone", "email"}


def _scrub(obj):
    if isinstance(obj, dict):
        return {k: ("[redacted]" if k.lower() in SENSITIVE_KEYS else _scrub(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub(v) for v in obj]
    if isinstance(obj, str):
        return redact(obj)
    return obj


def _before_send(event, _hint):
    req = event.get("request")
    if req:
        req.pop("data", None)  # never ship request bodies
        req.pop("cookies", None)
        if "headers" in req:
            req["headers"] = _scrub(req["headers"])
        if req.get("query_string"):
            req["query_string"] = redact(str(req["query_string"]))
    for key in ("extra", "contexts", "breadcrumbs", "logentry"):
        if key in event:
            event[key] = _scrub(event[key])
    if isinstance(event.get("message"), str):
        event["message"] = redact(event["message"])
    # Exception messages can carry what a failing call was given (a URL with a
    # token, a DSN with a password): redact them like log lines.
    for exc in (event.get("exception") or {}).get("values") or []:
        if isinstance(exc.get("value"), str):
            exc["value"] = redact(exc["value"])
    return event


def init_sentry(component: str) -> bool:
    s = get_settings()
    if not s.sentry_dsn:
        return False
    import sentry_sdk

    options = dict(
        dsn=s.sentry_dsn,
        environment=s.environment,
        release=s.release or None,
        traces_sample_rate=s.sentry_traces_sample_rate,
        before_send=_before_send,
    )
    if int(sentry_sdk.VERSION.split(".")[0]) >= 3:
        # SDK 3 replaced send_default_pii with data_collection (and rejects the old option).
        options["data_collection"] = {
            "user_info": False,
            "http_bodies": [],
            "database_query_data": False,
            "stack_frame_variables": False,
        }
    else:
        options["send_default_pii"] = False
    sentry_sdk.init(**options)
    sentry_sdk.set_tag("component", component)
    log.info("sentry enabled", extra={"component": component})
    return True


def init_otel(component: str, app=None, engine=None) -> bool:
    s = get_settings()
    if not (s.otel_enabled and os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")):
        return False
    global _meter
    from opentelemetry import metrics, trace
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    resource = Resource.create({"service.name": f"campal-{component}", "deployment.environment": s.environment,
                                "service.version": s.release or "dev"})
    tp = TracerProvider(resource=resource)
    tp.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(tp)
    metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter())]))
    _meter = metrics.get_meter("campal")

    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    from opentelemetry.instrumentation.redis import RedisInstrumentor
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

    if app is not None:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app, excluded_urls="healthz,readyz")
    if engine is not None:
        SQLAlchemyInstrumentor().instrument(engine=engine)
    RedisInstrumentor().instrument()
    HTTPXClientInstrumentor().instrument()
    log.info("opentelemetry enabled", extra={"component": component})
    return True


def count(name: str, value: int = 1, **attrs) -> None:
    """Business counters (checkout/payment/job failures). No-op without OTel."""
    if _meter is None:
        return
    c = _counters.get(name) or _counters.setdefault(name, _meter.create_counter(f"campal.{name}"))
    c.add(value, {k: str(v) for k, v in attrs.items()})


def record_ms(name: str, ms: float, **attrs) -> None:
    if _meter is None:
        return
    h = _histograms.get(name) or _histograms.setdefault(name, _meter.create_histogram(f"campal.{name}", unit="ms"))
    h.record(ms, {k: str(v) for k, v in attrs.items()})


@contextmanager
def timed(name: str, **attrs):
    """Measure a block (e.g. one Swiggy MCP tool call): histogram + structured log line."""
    start = perf_counter()
    outcome = "ok"
    try:
        yield
    except BaseException:
        outcome = "error"
        raise
    finally:
        ms = round((perf_counter() - start) * 1000, 1)
        record_ms(name, ms, outcome=outcome, **attrs)
        logging.getLogger("campal.timing").info(name, extra={"duration_ms": ms, "outcome": outcome, **attrs})
