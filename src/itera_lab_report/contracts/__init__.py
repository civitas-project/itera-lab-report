"""Versioned external contracts and wire schemas."""

from __future__ import annotations

from itera_lab_report.contracts.diagnostics import (
    CONTRACT_SCHEMA_VERSION,
    CheckStatus,
    DiagnosticSeverity,
    DoctorProbeResult,
    DoctorReport,
    VersionReport,
)
from itera_lab_report.contracts.envelopes import (
    CommandRequest,
    DiagnosticRecord,
    ResultEnvelope,
    ResultStatus,
    map_domain_error_to_exit_code,
    map_domain_error_to_status,
    to_domain_command,
)

__all__ = [
    "CONTRACT_SCHEMA_VERSION",
    "CheckStatus",
    "CommandRequest",
    "DiagnosticRecord",
    "DiagnosticSeverity",
    "DoctorProbeResult",
    "DoctorReport",
    "ResultEnvelope",
    "ResultStatus",
    "VersionReport",
    "map_domain_error_to_exit_code",
    "map_domain_error_to_status",
    "to_domain_command",
]
