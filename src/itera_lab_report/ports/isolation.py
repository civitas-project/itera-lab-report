"""Port contracts for OS-enforced sandboxed plugin and tool execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from itera_lab_report.contracts.worker import ResourceLimits


_EMPTY_ENV: Mapping[str, str] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class SandboxExecutionSpec:
    """Explicit parameters for one isolated subprocess execution."""

    command: tuple[str, ...]
    work_dir: Path
    limits: ResourceLimits
    ro_binds: tuple[tuple[Path, str], ...] = ()
    env_overrides: Mapping[str, str] = field(default_factory=lambda: _EMPTY_ENV)
    stdin_bytes: bytes = b""


@dataclass(frozen=True, slots=True)
class SandboxExecutionResult:
    """Bounded capture of an isolated execution outcome."""

    returncode: int
    stdout: bytes
    stderr: bytes
    timed_out: bool
    truncated: bool
    sandbox_kind: str


class SandboxRunnerPort(Protocol):
    """Port interface for OS-level namespace, filesystem, and resource confinement."""

    def run(self, spec: SandboxExecutionSpec) -> SandboxExecutionResult:
        """Execute ``spec.command`` confined to ``spec.work_dir`` without secret leakage."""
        ...
