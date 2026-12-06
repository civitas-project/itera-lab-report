"""Host platform, toolchain, isolation, and credential probes."""

from __future__ import annotations

import os
import platform
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import keyring

from itera_lab_report import PACKAGE_NAME, __version__
from itera_lab_report.contracts.diagnostics import CheckStatus, DoctorProbeResult, VersionReport

_PROBE_TIMEOUT_SECONDS = 5.0


def _run_tool_version(binary_name: str, args: list[str]) -> tuple[bool, str]:
    """Run a bounded version command using an explicit executable path."""
    resolved = shutil.which(binary_name)
    if resolved is None:
        return (False, f"{binary_name} not found in PATH")
    try:
        completed = subprocess.run(  # noqa: S603
            [resolved, *args],
            capture_output=True,
            text=True,
            timeout=_PROBE_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return (False, f"{binary_name} execution failed: {exc}")
    output = (completed.stdout or completed.stderr).strip().splitlines()
    first_line = output[0] if output else f"exit={completed.returncode}"
    return (completed.returncode == 0, first_line)


def _build_linux_bwrap_probe_cmd(bwrap_bin: str) -> list[str]:
    """Build a minimal read-only bubblewrap command matching local system layout."""
    cmd = [
        bwrap_bin,
        "--unshare-all",
        "--cap-drop",
        "ALL",
        "--new-session",
        "--die-with-parent",
        "--clearenv",
        "--setenv",
        "PATH",
        "/usr/bin:/bin",
    ]
    if Path("/usr").is_dir():
        cmd.extend(["--ro-bind", "/usr", "/usr"])
    for root_dir in ("/bin", "/lib", "/lib64"):
        p = Path(root_dir)
        if p.is_symlink():
            target = p.readlink()
            cmd.extend(["--symlink", str(target), root_dir])
        elif p.is_dir():
            cmd.extend(["--ro-bind", root_dir, root_dir])
    # Private isolated tmpfs inside bubblewrap container, not a host /tmp file.
    cmd.extend(["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"])  # noqa: S108
    python_exe = Path(sys.executable).resolve()
    if python_exe.exists() and str(python_exe).startswith("/usr/"):
        cmd.extend([str(python_exe), "-c", "import sys; print(sys.version_info[:2])"])
    else:
        cmd.extend(["/bin/true"])
    return cmd


class HostSystemProbe:
    """Real environment probe implementing ``SystemProbePort``."""

    def detect_platform_profile(self) -> str:
        """Return normalized OS-architecture profile identifier."""
        sys_name = platform.system().lower()
        machine = platform.machine().lower()
        arch_aliases = {
            "amd64": "x86_64",
            "x86_64": "x86_64",
            "arm64": "aarch64" if sys_name == "linux" else "arm64",
            "aarch64": "aarch64" if sys_name == "linux" else "arm64",
        }
        norm_arch = arch_aliases.get(machine, machine)
        return f"{sys_name}-{norm_arch}"

    def read_version_info(self) -> VersionReport:
        """Collect runtime version identifiers."""
        return VersionReport(
            package=PACKAGE_NAME,
            version=__version__,
            python_version=platform.python_version(),
            platform=self.detect_platform_profile(),
            sqlite_version=sqlite3.sqlite_version,
        )

    def collect_probes(self) -> tuple[DoctorProbeResult, ...]:
        """Execute deterministic host readiness checks."""
        probes: list[DoctorProbeResult] = [
            self._probe_python(),
            self._probe_sqlite(),
            self._probe_binary("toolchain.uv", "toolchain", "uv", ["--version"], required=True),
            self._probe_binary(
                "toolchain.typst",
                "renderer",
                "typst",
                ["--version"],
                required=True,
                remediation="Install Typst CLI matching the active release profile.",
            ),
            self._probe_isolation(),
            self._probe_keyring(),
            self._probe_binary(
                "pdf.pdftotext",
                "ingestion",
                "pdftotext",
                ["-v"],
                required=False,
                remediation="Install poppler-utils if CLI layout extraction is needed.",
            ),
            self._probe_binary(
                "ocr.tesseract",
                "ingestion",
                "tesseract",
                ["--version"],
                required=False,
                remediation="Install tesseract-ocr for scanned PDF pages lacking a text layer.",
            ),
            self._probe_binary(
                "course.oop.javac",
                "course-runtime",
                "javac",
                ["-version"],
                required=False,
                remediation="Install JDK >= 17 for automated OOP Java compilation proofs.",
            ),
            self._probe_release_qualification(),
            self._probe_binary(
                "diagrams.plantuml",
                "diagrams",
                "plantuml",
                ["-version"],
                required=False,
                remediation="Install PlantUML to render .puml diagrams into vector SVG.",
            ),
        ]
        return tuple(probes)

    def _probe_release_qualification(self) -> DoctorProbeResult:
        """G6 release-target qualification (IMP-01 wiring).

        A target counts as qualified only when explicitly listed in
        ITERA_RELEASE_QUALIFIED_TARGETS; absence is BLOCKED, never PASS
        by declaration.
        """
        from itera_lab_report.governance import GateVerdictStatus, evaluate_release_gate

        profile = self.detect_platform_profile()
        env_targets = os.environ.get("ITERA_RELEASE_QUALIFIED_TARGETS", "")
        targets = {x.strip() for x in env_targets.split(",") if x.strip()}
        qualified: bool | None = True if profile in targets else None
        verdict = evaluate_release_gate(
            target_id=profile,
            target_revision=0,
            qualified=qualified,
            verifier_identity="doctor-probe",
        )
        passed = verdict.result == GateVerdictStatus.PASS
        return DoctorProbeResult(
            check_id="release.g6_qualification",
            category="release",
            status=CheckStatus.PASS if passed else CheckStatus.BLOCKED,
            summary=f"G6 release qualification for {profile}: {verdict.result.value}",
            detail="; ".join(verdict.diagnostics)
            or f"{profile} listed in ITERA_RELEASE_QUALIFIED_TARGETS",
            remediation=None
            if passed
            else "Qualify this target on a native runner and list it in "
            "ITERA_RELEASE_QUALIFIED_TARGETS.",
            required_for_local=False,
        )

    def _probe_python(self) -> DoctorProbeResult:
        ver = sys.version_info
        ver_str = platform.python_version()
        ok = (ver.major, ver.minor) == (3, 14)
        return DoctorProbeResult(
            check_id="runtime.cpython",
            category="runtime",
            status=CheckStatus.PASS if ok else CheckStatus.FAIL,
            summary=f"CPython {ver_str}",
            detail=f"executable={sys.executable}",
            remediation=None if ok else "Run ITERA Lab Report under pinned CPython 3.14.x.",
            required_for_local=True,
        )

    def _probe_sqlite(self) -> DoctorProbeResult:
        ver = sqlite3.sqlite_version
        return DoctorProbeResult(
            check_id="persistence.sqlite",
            category="persistence",
            status=CheckStatus.PASS,
            summary=f"SQLite {ver}",
            detail="stdlib sqlite3 operational",
            required_for_local=True,
        )

    def _probe_binary(
        self,
        check_id: str,
        category: str,
        binary: str,
        args: list[str],
        *,
        required: bool,
        remediation: str | None = None,
    ) -> DoctorProbeResult:
        ok, detail = _run_tool_version(binary, args)
        if ok:
            status = CheckStatus.PASS
        elif required:
            status = CheckStatus.FAIL
        else:
            status = CheckStatus.WARN
        return DoctorProbeResult(
            check_id=check_id,
            category=category,
            status=status,
            summary=detail if ok else f"{binary} unavailable",
            detail=detail,
            remediation=None if ok else remediation,
            required_for_local=required,
        )

    def _probe_isolation(self) -> DoctorProbeResult:
        sys_name = platform.system().lower()
        if sys_name != "linux":
            return DoctorProbeResult(
                check_id="security.isolation.tier2",
                category="security",
                status=CheckStatus.BLOCKED,
                summary=f"Tier-2 OS isolation unverified on {sys_name}",
                detail="Only Linux bubblewrap isolation is currently implemented and tested.",
                remediation="Untrusted Tier-2 plugin execution remains fail-closed on this OS.",
                required_for_local=False,
            )

        bwrap_bin = shutil.which("bwrap")
        if bwrap_bin is None:
            return DoctorProbeResult(
                check_id="security.isolation.tier2",
                category="security",
                status=CheckStatus.BLOCKED,
                summary="bubblewrap (bwrap) not installed; Tier-2 untrusted plugins fail closed",
                detail="Tier-0 and Tier-1 built-in operations remain available.",
                remediation="Install bubblewrap with unprivileged user namespaces enabled.",
                required_for_local=False,
            )

        cmd = _build_linux_bwrap_probe_cmd(bwrap_bin)
        try:
            res = subprocess.run(  # noqa: S603
                cmd,
                capture_output=True,
                text=True,
                timeout=_PROBE_TIMEOUT_SECONDS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return DoctorProbeResult(
                check_id="security.isolation.tier2",
                category="security",
                status=CheckStatus.BLOCKED,
                summary="bubblewrap probe failed; Tier-2 untrusted plugins fail closed",
                detail=str(exc),
                remediation="Ensure kernel permits unprivileged user namespaces for bwrap.",
                required_for_local=False,
            )

        if res.returncode == 0:
            return DoctorProbeResult(
                check_id="security.isolation.tier2",
                category="security",
                status=CheckStatus.PASS,
                summary="bubblewrap --unshare-all --cap-drop ALL --clearenv verified",
                detail=f"bwrap={bwrap_bin}",
                required_for_local=False,
            )

        err = (res.stderr or res.stdout).strip()
        return DoctorProbeResult(
            check_id="security.isolation.tier2",
            category="security",
            status=CheckStatus.BLOCKED,
            summary="bubblewrap probe rejected; Tier-2 untrusted plugins fail closed",
            detail=err,
            remediation="Verify unprivileged user namespace permissions for bwrap.",
            required_for_local=False,
        )

    def _probe_keyring(self) -> DoctorProbeResult:
        try:
            backend = keyring.get_keyring()
        except Exception as exc:  # noqa: BLE001
            return DoctorProbeResult(
                check_id="security.keyring",
                category="security",
                status=CheckStatus.WARN,
                summary="Keyring probe errored; credential storage fails closed",
                detail=str(exc),
                remediation=(
                    "Configure SecretService/OS keyring or explicit protected credential env."
                ),
                required_for_local=False,
            )

        backend_name = f"{type(backend).__module__}.{type(backend).__qualname__}"
        if "fail.Keyring" in backend_name or "null.Keyring" in backend_name:
            return DoctorProbeResult(
                check_id="security.keyring",
                category="security",
                status=CheckStatus.WARN,
                summary="No active OS keyring daemon; credential persistence fails closed",
                detail=f"backend={backend_name}",
                remediation=(
                    "Start an unlocked SecretService/KWallet session or use explicit "
                    "non-persisted scoped credentials for headless profiles."
                ),
                required_for_local=False,
            )

        return DoctorProbeResult(
            check_id="security.keyring",
            category="security",
            status=CheckStatus.PASS,
            summary=f"OS keyring available ({type(backend).__name__})",
            detail=f"backend={backend_name}",
            required_for_local=False,
        )
