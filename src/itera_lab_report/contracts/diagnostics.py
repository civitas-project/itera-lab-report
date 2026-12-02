"""Strict Pydantic contracts for system version and doctor diagnostics."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_SCHEMA_VERSION = "1.0.0"


class CheckStatus(StrEnum):
    """Outcome classification for diagnostic probes."""

    PASS = "pass"  # noqa: S105 - diagnostic status literal, not a credential
    WARN = "warn"
    FAIL = "fail"
    BLOCKED = "blocked"


class DiagnosticSeverity(StrEnum):
    """Severity level for structured diagnostics."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class StrictModel(BaseModel):
    """Base contract rejecting unknown fields and implicit coercion."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class DoctorProbeResult(StrictModel):
    """Single environment or toolchain check emitted by ``itera-lab-report doctor``."""

    check_id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    status: CheckStatus
    summary: str = Field(min_length=1)
    detail: str = ""
    remediation: str | None = None
    required_for_local: bool = True


class DoctorReport(StrictModel):
    """Aggregated non-secret host readiness report."""

    schema_version: str = CONTRACT_SCHEMA_VERSION
    package_version: str
    python_version: str
    platform_profile: str
    overall_status: CheckStatus
    probes: tuple[DoctorProbeResult, ...]
    blockers: tuple[str, ...] = ()


class VersionReport(StrictModel):
    """Structured output for ``itera-lab-report version``."""

    schema_version: str = CONTRACT_SCHEMA_VERSION
    package: str
    version: str
    python_version: str
    platform: str
    sqlite_version: str
