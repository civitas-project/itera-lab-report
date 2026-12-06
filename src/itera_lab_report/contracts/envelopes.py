"""Strict versioned external command/result contracts and domain mappers."""

from __future__ import annotations

import math
from enum import StrEnum
from typing import Any

from pydantic import Field, field_validator, model_validator

from itera_lab_report.contracts.diagnostics import CONTRACT_SCHEMA_VERSION, StrictModel
from itera_lab_report.domain.commands import CommandEnvelope, CommandKind
from itera_lab_report.domain.errors import DomainError, ExitCode
from itera_lab_report.domain.ids import SchemaVersion
from itera_lab_report.domain.values import ActorRole, JsonValue, freeze_value, parse_utc_timestamp

_MAX_PAYLOAD_DEPTH = 16
_MAX_PAYLOAD_ITEMS = 512
_MAX_PAYLOAD_STRING_BYTES = 1024 * 1024

type ContractScalar = str | int | float | bool | None
type ContractValue = ContractScalar | list["ContractValue"] | dict[str, "ContractValue"]


class ResultStatus(StrEnum):
    """Canonical outcome status returned across CLI, SDK, MCP, and Authority API."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"
    BLOCKED = "blocked"
    CONFLICT = "conflict"
    FAILED = "failed"
    UNKNOWN = "unknown"


class DiagnosticRecord(StrictModel):
    """Machine-readable diagnostic entry without sensitive payloads."""

    code: str = Field(min_length=1)
    severity: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    affected_ids: tuple[str, ...] = ()
    retryable: bool = False
    protected_refs: tuple[str, ...] = ()


def _validate_bounded_value(value: Any, *, depth: int, counter: list[int]) -> ContractValue:
    if depth > _MAX_PAYLOAD_DEPTH:
        raise ValueError(f"Payload nesting depth exceeds maximum {_MAX_PAYLOAD_DEPTH}")
    counter[0] += 1
    if counter[0] > _MAX_PAYLOAD_ITEMS:
        raise ValueError(f"Payload element count exceeds maximum {_MAX_PAYLOAD_ITEMS}")
    if isinstance(value, str):
        counter[1] += len(value.encode("utf-8"))
        if counter[1] > _MAX_PAYLOAD_STRING_BYTES:
            raise ValueError(f"Payload string bytes exceed maximum {_MAX_PAYLOAD_STRING_BYTES}")
        return value
    if value is None or isinstance(value, (int, bool)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Non-finite float (NaN/Infinity) is forbidden")
        return value
    if isinstance(value, list):
        items: list[object] = value
        return [_validate_bounded_value(item, depth=depth + 1, counter=counter) for item in items]
    if isinstance(value, dict):
        raw_dict: dict[object, object] = value
        out: dict[str, ContractValue] = {}
        for k, v in raw_dict.items():
            if not isinstance(k, str):
                raise TypeError("Payload dictionary keys must be str")
            out[k] = _validate_bounded_value(v, depth=depth + 1, counter=counter)
        return out
    raise TypeError(f"Unsupported payload value type: {type(value).__name__}")


class CommandRequest(StrictModel):
    """External strict command request prior to server-derived actor binding."""

    schema_version: str = CONTRACT_SCHEMA_VERSION
    command_id: str = Field(min_length=1, max_length=128)
    correlation_id: str = Field(min_length=1, max_length=128)
    scope_ref: str = Field(min_length=1, max_length=256)
    expected_revisions: dict[str, int] = Field(default_factory=dict)
    command_kind: CommandKind
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("schema_version")
    @classmethod
    def _check_schema_version(cls, val: str) -> str:
        parsed = SchemaVersion.parse(val)
        if parsed.major != 1:
            raise ValueError(f"Unsupported contract major version {parsed.major}")
        return val

    @field_validator("expected_revisions")
    @classmethod
    def _check_revisions(cls, val: dict[str, int]) -> dict[str, int]:
        for k, rev in val.items():
            if isinstance(rev, bool) or rev < 0:
                raise ValueError(f"Expected revision for {k!r} must be non-negative integer")
        return val

    @field_validator("payload")
    @classmethod
    def _check_payload_bounds(cls, val: dict[str, Any]) -> dict[str, Any]:
        checked = _validate_bounded_value(val, depth=0, counter=[0, 0])
        if not isinstance(checked, dict):
            raise TypeError("payload must be a JSON object")
        return checked

    @model_validator(mode="after")
    def _check_optional_timestamps(self) -> CommandRequest:
        for ts_key in ("expires_at_utc", "grant_expires_at_utc"):
            if ts_key in self.payload and isinstance(self.payload[ts_key], str):
                parse_utc_timestamp(self.payload[ts_key])
        return self


class ResultEnvelope(StrictModel):
    """Unified command/query result contract across CLI, MCP, SDK, and HTTP."""

    schema_version: str = CONTRACT_SCHEMA_VERSION
    request_id: str = Field(min_length=1)
    status: ResultStatus
    committed_revisions: dict[str, int] = Field(default_factory=dict)
    projection_watermark: int = 0
    data: dict[str, Any] = Field(default_factory=dict)
    diagnostics: tuple[DiagnosticRecord, ...] = ()
    blockers: tuple[str, ...] = ()


def to_domain_command(
    request: CommandRequest,
    *,
    authenticated_actor_ref: str,
    authenticated_actor_role: ActorRole | None = None,
) -> CommandEnvelope:
    """Bind server-derived actor identity and map strict DTO to pure domain command."""
    frozen_payload = freeze_value(request.payload)
    if not isinstance(frozen_payload, dict) and not hasattr(frozen_payload, "items"):
        raise DomainError("VALIDATION_ERROR", "Command payload must be a mapping")
    payload_map: dict[str, JsonValue] = dict(frozen_payload)  # type: ignore[arg-type]
    return CommandEnvelope(
        schema_version=SchemaVersion.parse(request.schema_version),
        command_id=request.command_id,
        correlation_id=request.correlation_id,
        actor_ref=authenticated_actor_ref,
        scope_ref=request.scope_ref,
        expected_revisions=request.expected_revisions,
        command_kind=request.command_kind,
        payload=payload_map,
        actor_role=authenticated_actor_role,
    )


def map_domain_error_to_exit_code(code: str) -> ExitCode:
    """Map domain error code to stable CLI exit code."""
    if code in ("REVISION_CONFLICT", "ALREADY_EXISTS", "DUPLICATE_CONFLICT"):
        return ExitCode.REVISION_CONFLICT
    if code in ("POLICY_BLOCKER", "UNAUTHORIZED", "FINALIZATION_BLOCKED", "SECURITY_ERROR"):
        return ExitCode.POLICY_BLOCKER
    if code in (
        "VALIDATION_ERROR",
        "DAG_CYCLE",
        "INVALID_TRANSITION",
        "NOT_FOUND",
        "PROTECTED_PAYLOAD_REQUIRED",
    ):
        return ExitCode.INPUT_ERROR
    if code in ("OUTCOME_UNKNOWN",):
        return ExitCode.UNKNOWN_OUTCOME
    return ExitCode.EXECUTION_FAILURE


def map_domain_error_to_status(code: str) -> ResultStatus:
    """Map domain error code to canonical ResultStatus."""
    if code in ("REVISION_CONFLICT", "ALREADY_EXISTS", "DUPLICATE_CONFLICT"):
        return ResultStatus.CONFLICT
    if code in ("POLICY_BLOCKER", "UNAUTHORIZED", "FINALIZATION_BLOCKED", "SECURITY_ERROR"):
        return ResultStatus.BLOCKED
    if code in (
        "VALIDATION_ERROR",
        "DAG_CYCLE",
        "INVALID_TRANSITION",
        "NOT_FOUND",
        "PROTECTED_PAYLOAD_REQUIRED",
    ):
        return ResultStatus.REJECTED
    if code == "OUTCOME_UNKNOWN":
        return ResultStatus.UNKNOWN
    return ResultStatus.FAILED
