"""Strict worker, lease, plugin manifest, and isolation contracts."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import Field, field_validator

from itera_lab_report.contracts.diagnostics import CONTRACT_SCHEMA_VERSION, StrictModel
from itera_lab_report.domain.ids import ProtectionDomain, SchemaVersion


def _coerce_json_tuple(value: object) -> object:
    if isinstance(value, list):
        return tuple(value)  # type: ignore[arg-type]
    return value


class PluginTier(StrEnum):
    """Plugin isolation trust tiers."""

    TIER_0_NATIVE = "tier0"
    TIER_1_ISOLATED = "tier1"
    TIER_2_PRIVILEGED_TOOL = "tier2"


class ResourceLimits(StrictModel):
    """Explicit resource budget enforced on isolated plugin execution."""

    max_wall_seconds: float = Field(default=30.0, gt=0.0, le=600.0)
    max_memory_mb: int = Field(default=512, ge=32, le=16384)
    max_output_bytes: int = Field(default=1_048_576, ge=1024, le=16_777_216)
    max_open_files: int = Field(default=64, ge=16, le=4096)
    enforce_address_space: bool = True
    allow_network: bool = False


class PluginManifestContract(StrictModel):
    """Versioned plugin manifest with hash pinning and declared capabilities."""

    manifest_version: str = CONTRACT_SCHEMA_VERSION
    plugin_id: str = Field(min_length=1, max_length=128)
    version: str = Field(min_length=1, max_length=64)
    api_version: str = Field(default="1.0.0", min_length=5, max_length=32)
    plugin_hash: str = Field(min_length=16, max_length=128)
    course_keys: tuple[str, ...] = Field(min_length=1)
    tier: PluginTier
    requested_capabilities: tuple[str, ...] = Field(min_length=1)
    supported_platforms: tuple[str, ...] = ("linux-x86_64",)
    declared_tools: dict[str, str] = Field(default_factory=dict)
    resource_limits: ResourceLimits = Field(default_factory=ResourceLimits)

    @field_validator("api_version")
    @classmethod
    def _validate_api_semver(cls, value: str) -> str:
        SchemaVersion.parse(value)
        return value


class ClaimLeaseRequest(StrictModel):
    """Worker request to claim and lease one operation attempt."""

    schema_version: str = CONTRACT_SCHEMA_VERSION
    command_id: str = Field(min_length=1, max_length=128)
    correlation_id: str = Field(min_length=1, max_length=128)
    operation_id: str = Field(min_length=1, max_length=128)
    attempt_id: str = Field(min_length=1, max_length=128)
    worker_id: str = Field(min_length=1, max_length=128)
    expected_operation_revision: int = Field(ge=1)
    lease_ttl_seconds: int = Field(default=30, ge=1, le=3600)


class ClaimLeaseResponse(StrictModel):
    """Authority grant of a fenced execution lease for one attempt."""

    schema_version: str = CONTRACT_SCHEMA_VERSION
    attempt_id: str
    operation_id: str
    report_id: str
    task_id: str
    capability_name: str
    fence_token: int = Field(ge=1)
    input_fingerprint: str
    lease_expires_at_utc: str
    expected_operation_revision: int = Field(ge=1)
    spec_ref: dict[str, str] | None = None
    committed_revisions: dict[str, int] = Field(default_factory=dict)
    spec_sha256: str = ""
    plugin_id: str = ""
    plugin_hash: str = ""
    scope_ref: str = ""


class LeaseHeartbeatRequest(StrictModel):
    """Heartbeat renewal tied to explicit attempt_id and fence_token."""

    attempt_id: str = Field(min_length=1, max_length=128)
    fence_token: int = Field(ge=1)
    worker_id: str = Field(min_length=1, max_length=128)
    lease_ttl_seconds: int = Field(default=30, ge=1, le=3600)


class LeaseHeartbeatResponse(StrictModel):
    """Lease renewal verdict; ``active=False`` instructs worker to abort immediately."""

    attempt_id: str
    fence_token: int
    active: bool
    lease_expires_at_utc: str | None = None
    reason: str = ""
    operation_revision: int | None = None


class SubmitAttemptOutcomeRequest(StrictModel):
    """Worker submission of terminal or unknown attempt outcome gated by fence token."""

    schema_version: str = CONTRACT_SCHEMA_VERSION
    command_id: str = Field(min_length=1, max_length=128)
    correlation_id: str = Field(min_length=1, max_length=128)
    operation_id: str = Field(min_length=1, max_length=128)
    attempt_id: str = Field(min_length=1, max_length=128)
    fence_token: int = Field(ge=1)
    expected_operation_revision: int = Field(ge=1)
    outcome: Literal["verified", "candidate", "failed", "unknown"]
    diagnostics: tuple[str, ...] = ()
    metadata: dict[str, Any] = Field(default_factory=dict)
    artifact_refs: tuple[dict[str, str], ...] = ()
    plugin_id: str = ""
    plugin_hash: str = ""

    @field_validator("diagnostics", mode="before")
    @classmethod
    def _coerce_diagnostics(cls, value: object) -> object:
        return _coerce_json_tuple(value)

    @field_validator("artifact_refs", mode="before")
    @classmethod
    def _coerce_artifact_refs(cls, value: object) -> object:
        return _coerce_json_tuple(value)


class StageBlobResponse(StrictModel):
    """Metadata returned by authority blob staging endpoint."""

    ref_id: str
    domain: ProtectionDomain
    pin_id: str
    size_bytes: int = Field(ge=0)
    sha256_hex: str
