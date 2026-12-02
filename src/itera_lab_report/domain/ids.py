"""Pure opaque typed identities and protected references for ITERA Lab Report domain."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from itera_lab_report.domain.errors import DomainError

_OPAQUE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


def validate_opaque_id(value: str, *, field_name: str = "id") -> str:
    """Validate an opaque identifier rejecting traversal, whitespace, and personal blanks."""
    if not _OPAQUE_ID_RE.match(value):
        raise DomainError(
            "VALIDATION_ERROR",
            f"Invalid opaque {field_name}: must match {_OPAQUE_ID_RE.pattern}",
        )
    if ".." in value:
        raise DomainError(
            "VALIDATION_ERROR",
            f"Invalid opaque {field_name}: path traversal sequence '..' is forbidden",
        )
    return value


class ProtectionDomain(StrEnum):
    """Data classification domains for partitioned content-addressed storage."""

    PUBLIC = "public"
    WORKSPACE = "workspace"
    SENSITIVE = "sensitive"
    RESTRICTED = "restricted"


@dataclass(frozen=True, slots=True)
class ProtectedRef:
    """Opaque reference to protected CAS bytes without exposing raw personal hashes."""

    ref_id: str
    domain: ProtectionDomain

    def __post_init__(self) -> None:
        validate_opaque_id(self.ref_id, field_name="protected_ref.ref_id")


@dataclass(frozen=True, slots=True)
class SchemaVersion:
    """Semantic version of a wire or event contract, distinct from aggregate revision."""

    major: int
    minor: int
    patch: int

    def __post_init__(self) -> None:
        if self.major < 0 or self.minor < 0 or self.patch < 0:
            raise DomainError("VALIDATION_ERROR", "SchemaVersion components must be non-negative")

    @classmethod
    def parse(cls, raw: str) -> SchemaVersion:
        """Parse ``MAJOR.MINOR.PATCH`` string strictly."""
        match = _SEMVER_RE.match(raw)
        if match is None:
            raise DomainError("VALIDATION_ERROR", f"Invalid schema version: {raw!r}")
        return cls(int(match.group(1)), int(match.group(2)), int(match.group(3)))

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"


type WorkspaceId = str
type SemesterId = str
type CourseInstanceId = str
type ReportId = str
type TaskId = str
type OperationId = str
type AttemptId = str
type CommandId = str
type EventId = str
type TransactionId = str
type CorrelationId = str
type CausationId = str
type SourceId = str
type GapId = str
type DecisionId = str
type EvidenceId = str
type ClaimId = str
type ActorRef = str
type StreamId = str
type ScopeRef = str
