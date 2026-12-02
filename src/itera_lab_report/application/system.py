"""Application handlers for system version and environment diagnostics."""

from __future__ import annotations

import platform
from typing import TYPE_CHECKING

from itera_lab_report import __version__
from itera_lab_report.contracts.diagnostics import CheckStatus, DoctorReport, VersionReport

if TYPE_CHECKING:
    from itera_lab_report.ports.diagnostics import SystemProbePort


def collect_version_report(probe: SystemProbePort) -> VersionReport:
    """Return structured version metadata through the probe port."""
    return probe.read_version_info()


def collect_doctor_report(probe: SystemProbePort) -> DoctorReport:
    """Evaluate host readiness without silently downgrading required failures."""
    probes = probe.collect_probes()
    blockers: list[str] = []
    overall = CheckStatus.PASS

    for item in probes:
        if item.status == CheckStatus.FAIL:
            if item.required_for_local:
                overall = CheckStatus.FAIL
            elif overall == CheckStatus.PASS:
                overall = CheckStatus.WARN
            blockers.append(f"{item.check_id}: {item.summary}")
        elif item.status == CheckStatus.BLOCKED:
            if item.required_for_local and overall != CheckStatus.FAIL:
                overall = CheckStatus.BLOCKED
            elif overall == CheckStatus.PASS:
                overall = CheckStatus.WARN
            blockers.append(f"{item.check_id}: {item.summary}")
        elif item.status == CheckStatus.WARN and overall == CheckStatus.PASS:
            overall = CheckStatus.WARN

    return DoctorReport(
        package_version=__version__,
        python_version=platform.python_version(),
        platform_profile=probe.detect_platform_profile(),
        overall_status=overall,
        probes=probes,
        blockers=tuple(blockers),
    )
