"""Pure domain errors and deterministic exit codes."""

from __future__ import annotations

from enum import IntEnum


class ExitCode(IntEnum):
    """Canonical process exit codes mapped from application outcomes."""

    SUCCESS = 0
    INPUT_ERROR = 2
    POLICY_BLOCKER = 3
    REVISION_CONFLICT = 4
    EXECUTION_FAILURE = 5
    UNKNOWN_OUTCOME = 6
    CANCELLED = 7


class DomainError(Exception):
    """Base error for pure domain rule and invariant violations."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
