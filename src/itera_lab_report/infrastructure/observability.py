"""Privacy-safe structured logging (structlog) and OpenTelemetry trace correlation."""

from __future__ import annotations

import logging
import re
import sys
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

import structlog
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider

if TYPE_CHECKING:
    from collections.abc import Generator, MutableMapping

_SENSITIVE_KEY_TOKENS = (
    "nim",
    "student_name",
    "personal_data",
    "secret",
    "token",
    "password",
    "authorization",
    "bearer",
    "raw_bytes",
    "private_key",
    "credential",
)

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", re.IGNORECASE)
_tracer_state = {"initialized": False}


def redact_sensitive_value(value: object) -> object:
    """Recursively scrub bearer secrets and sensitive map keys before logging."""
    if isinstance(value, str):
        return _BEARER_RE.sub(r"\1[REDACTED]", value)
    if isinstance(value, bytes):
        return f"<redacted:{len(value)}-bytes>"
    if isinstance(value, dict):
        raw_dict: dict[object, object] = value
        sanitized: dict[str, object] = {}
        for key, item in raw_dict.items():
            key_str = str(key)
            if any(tok in key_str.lower() for tok in _SENSITIVE_KEY_TOKENS):
                sanitized[key_str] = "[REDACTED]"
            else:
                sanitized[key_str] = redact_sensitive_value(item)
        return sanitized
    if isinstance(value, (list, tuple)):
        seq: list[object] | tuple[object, ...] = value
        return [redact_sensitive_value(item) for item in seq]
    return value


def _structlog_redact_processor(
    _logger: object,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    for key in list(event_dict.keys()):
        if any(tok in key.lower() for tok in _SENSITIVE_KEY_TOKENS):
            event_dict[key] = "[REDACTED]"
        else:
            event_dict[key] = redact_sensitive_value(event_dict[key])
    return event_dict


def configure_observability(*, log_level: int = logging.INFO) -> None:
    """Configure structlog -> stderr JSON output and OpenTelemetry tracer provider."""
    if not _tracer_state["initialized"]:
        trace.set_tracer_provider(TracerProvider())
        _tracer_state["initialized"] = True

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _structlog_redact_processor,
            structlog.processors.JSONRenderer(sort_keys=True),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str = "itera-lab-report") -> structlog.stdlib.BoundLogger | Any:
    """Return a structured stderr logger with redaction active."""
    configure_observability()
    return structlog.get_logger(name)


@contextmanager
def correlated_span(
    span_name: str,
    *,
    correlation_id: str,
    command_id: str = "",
    report_id: str = "",
    actor_ref: str = "",
) -> Generator[trace.Span]:
    """Bind structlog contextvars and OpenTelemetry span without sensitive fields."""
    configure_observability()
    tracer = trace.get_tracer("itera-lab-report")
    structlog.contextvars.bind_contextvars(
        correlation_id=correlation_id,
        command_id=command_id or None,
        report_id=report_id or None,
        actor_ref=actor_ref or None,
    )
    try:
        with tracer.start_as_current_span(span_name) as span:
            span.set_attribute("itera_lab_report.correlation_id", correlation_id)
            if command_id:
                span.set_attribute("itera_lab_report.command_id", command_id)
            if report_id:
                span.set_attribute("itera_lab_report.report_id", report_id)
            if actor_ref:
                span.set_attribute("itera_lab_report.actor_ref", actor_ref)
            yield span
    finally:
        structlog.contextvars.clear_contextvars()
