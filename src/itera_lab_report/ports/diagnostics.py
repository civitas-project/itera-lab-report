"""Port contract for host toolchain, isolation, and credential backend inspection."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from itera_lab_report.contracts.diagnostics import DoctorProbeResult, VersionReport


class SystemProbePort(Protocol):
    """Inspects runtime platform capabilities without mutating workspace state."""

    def read_version_info(self) -> VersionReport:
        """Return package, CPython, platform, and SQLite runtime metadata."""
        ...

    def collect_probes(self) -> tuple[DoctorProbeResult, ...]:
        """Run bounded deterministic checks for toolchain, sandbox, and keyring."""
        ...

    def detect_platform_profile(self) -> str:
        """Return normalized platform profile tag, e.g. ``linux-x86_64``."""
        ...
