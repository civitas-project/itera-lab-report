"""Immutable value primitives, canonical serialization, and workflow enums."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from types import MappingProxyType

from itera_lab_report.domain.errors import DomainError

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

type JsonScalar = str | int | float | bool | None
type JsonValue = JsonScalar | tuple["JsonValue", ...] | Mapping[str, "JsonValue"]


def freeze_value(value: object) -> JsonValue:
    """Recursively freeze dicts/lists/sets into immutable MappingProxyType/tuples."""
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise DomainError("VALIDATION_ERROR", "Canonical floats cannot be NaN or Infinity")
        return value
    if isinstance(value, Mapping):
        raw_map: Mapping[object, object] = value
        frozen: dict[str, JsonValue] = {}
        for k in sorted(raw_map.keys(), key=str):
            if not isinstance(k, str):
                raise DomainError("VALIDATION_ERROR", f"Mapping keys must be str, got {type(k)}")
            frozen[k] = freeze_value(raw_map[k])
        return MappingProxyType(frozen)
    if isinstance(value, (list, tuple)):
        seq: list[object] | tuple[object, ...] = value
        return tuple(freeze_value(item) for item in seq)
    raise DomainError("VALIDATION_ERROR", f"Unsupported canonical value type: {type(value)}")


def thaw_value(value: object) -> object:
    """Convert frozen MappingProxyType/tuples back into plain JSON-serializable objects."""
    if isinstance(value, Mapping):
        raw_map: Mapping[object, object] = value
        return {str(k): thaw_value(v) for k, v in raw_map.items()}
    if isinstance(value, tuple):
        seq: tuple[object, ...] = value
        return [thaw_value(item) for item in seq]
    return value


def canonical_json_bytes(value: object) -> bytes:
    """Deterministic UTF-8 JSON encoding rejecting NaN/Infinity."""
    plain = thaw_value(freeze_value(value))
    return json.dumps(
        plain,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def canonical_sha256_hex(value: object) -> str:
    """Compute SHA-256 hex digest of deterministic canonical JSON."""
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def parse_utc_timestamp(raw: str) -> datetime:
    """Parse an explicit timezone-aware UTC ISO-8601 timestamp."""
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise DomainError("VALIDATION_ERROR", f"Invalid UTC timestamp {raw!r}: {exc}") from exc
    if dt.tzinfo is None or dt.utcoffset() != UTC.utcoffset(dt):
        raise DomainError("VALIDATION_ERROR", f"Timestamp must be explicit UTC: {raw!r}")
    return dt.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class ContentDigest:
    """Validated lowercase SHA-256 hex digest."""

    sha256_hex: str

    def __post_init__(self) -> None:
        if not _SHA256_RE.match(self.sha256_hex):
            raise DomainError("VALIDATION_ERROR", "ContentDigest must be 64 lowercase hex chars")


class RiskTier(StrEnum):
    """Academic or operational risk classification."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class InvalidationDimension(StrEnum):
    """Typed dependency invalidation dimensions for task DAG propagation."""

    SEMANTIC = "semantic"
    EVIDENCE = "evidence"
    POLICY = "policy"
    RENDER = "render"
    PACKAGE = "package"


class GapSeverity(StrEnum):
    """Severity tiers for recorded evidence and policy gaps."""

    HARD_BLOCKER = "hard_blocker"
    REVIEW_NEEDED = "review_needed"
    ADVISORY = "advisory"


class GapStatus(StrEnum):
    """Resolution lifecycle of a recorded gap."""

    OPEN = "open"
    RESOLVED = "resolved"
    WAIVED_EXPIRED = "waived_expired"


class DecisionStatus(StrEnum):
    """Lifecycle status of a governed decision inbox item."""

    PENDING = "pending"
    RESOLVED = "resolved"
    INVALIDATED = "invalidated"
    EXPIRED = "expired"


class TaskState(StrEnum):
    """Lifecycle states for DAG tasks."""

    PENDING = "pending"
    READY = "ready"
    LEASED = "leased"
    RUNNING = "running"
    OUTCOME_UNKNOWN = "outcome_unknown"
    RECONCILING = "reconciling"
    RESULT_CANDIDATE = "result_candidate"
    VERIFIED = "verified"
    STALE = "stale"
    BLOCKED = "blocked"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ReportState(StrEnum):
    """Lifecycle states for reports."""

    DRAFT = "draft"
    ACTIVE = "active"
    CANDIDATE = "candidate"
    VERIFICATION_PENDING = "verification_pending"
    ACCEPTED_FINALIZED = "accepted_finalized"
    SUPERSEDED = "superseded"
    WITHDRAWN = "withdrawn"
    STALE = "stale"


class AttemptState(StrEnum):
    """Lifecycle states for durable worker execution attempts."""

    ISSUED = "issued"
    LEASED = "leased"
    RUNNING = "running"
    OUTCOME_UNKNOWN = "outcome_unknown"
    RECONCILING = "reconciling"
    RESULT_CANDIDATE = "result_candidate"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    INVALIDATED = "invalidated"
    CANCELLED = "cancelled"


class AcademicPolicyStatus(StrEnum):
    """Explicit fail-closed academic policy admission status."""

    UNKNOWN = "unknown"
    ALLOWED = "allowed"
    RESTRICTED_MANUAL_ONLY = "restricted_manual_only"
    PROHIBITED = "prohibited"


class ActorRole(StrEnum):
    """Authenticated actor categories."""

    HUMAN_OPERATOR = "human_operator"
    EXTERNAL_AGENT = "external_agent"
    EMBEDDED_AGENT = "embedded_agent"
    WORKER_NODE = "worker_node"
    VERIFIER_ACTOR = "verifier_actor"
    SYSTEM_AUTHORITY = "system_authority"


class CapabilityOperation(StrEnum):
    """Scoped operations governed by actor grants."""

    WORKSPACE_ADMIN = "workspace_admin"
    REPORT_PLAN = "report_plan"
    TASK_MUTATE = "task_mutate"
    TASK_EXECUTE = "task_execute"
    EVIDENCE_ATTACH = "evidence_attach"
    DECISION_RESOLVE = "decision_resolve"
    REPORT_FINALIZE = "report_finalize"
    PROTECTED_ERASE = "protected_erase"
    REPORT_READ = "report_read"
    GATE_VERDICT_RECORD = "gate_verdict_record"
