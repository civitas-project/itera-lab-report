"""M0 baseline smoke and contract tests for ITERA Lab Report CLI and diagnostics."""

from __future__ import annotations

import json
import sqlite3

import pytest
from typer.testing import CliRunner

from itera_lab_report import PACKAGE_NAME, __version__
from itera_lab_report.application.system import collect_doctor_report
from itera_lab_report.contracts.diagnostics import CheckStatus, DoctorProbeResult, VersionReport
from itera_lab_report.interfaces.cli.app import app

runner = CliRunner()


class _FakeFailProbe:
    def detect_platform_profile(self) -> str:
        return "linux-x86_64"

    def read_version_info(self) -> VersionReport:
        return VersionReport(
            package=PACKAGE_NAME,
            version=__version__,
            python_version="3.14.8",
            platform="linux-x86_64",
            sqlite_version=sqlite3.sqlite_version,
        )

    def collect_probes(self) -> tuple[DoctorProbeResult, ...]:
        return (
            DoctorProbeResult(
                check_id="toolchain.typst",
                category="renderer",
                status=CheckStatus.FAIL,
                summary="typst unavailable",
                required_for_local=True,
            ),
            DoctorProbeResult(
                check_id="security.isolation.tier2",
                category="security",
                status=CheckStatus.BLOCKED,
                summary="bwrap missing",
                required_for_local=False,
            ),
        )


@pytest.mark.unit
def test_version_cli_json_is_valid() -> None:
    result = runner.invoke(app, ["version", "--json"])
    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["package"] == "itera-lab-report"
    assert payload["version"] == __version__
    assert payload["python_version"].startswith("3.14.")


@pytest.mark.unit
def test_doctor_cli_json_runs_real_probes() -> None:
    result = runner.invoke(app, ["doctor", "--json"])
    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    checks = {item["check_id"]: item for item in payload["probes"]}
    assert checks["runtime.cpython"]["status"] == "pass"
    assert checks["persistence.sqlite"]["status"] == "pass"
    assert checks["toolchain.typst"]["status"] == "pass"
    assert "security.isolation.tier2" in checks
    assert "security.keyring" in checks


@pytest.mark.unit
def test_doctor_never_downgrades_required_failure() -> None:
    report = collect_doctor_report(_FakeFailProbe())
    assert report.overall_status == CheckStatus.FAIL
    assert any("toolchain.typst" in b for b in report.blockers)
