"""Empirical host workstation & toolchain inspector for Tools/Alat & Bahan sections."""

from __future__ import annotations

import platform
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class HostWorkstationSpec:
    """Verified hardware, OS, and compiler runtime metadata without sensitive fields."""

    cpu_model: str
    ram_total_mib: int
    kernel_release: str
    os_pretty_name: str
    python_version: str
    sqlite_version: str
    typst_version: str | None
    bwrap_version: str | None
    javac_version: str | None
    java_version: str | None
    plantuml_status: str
    tesseract_available: bool


def _read_proc_cpu_model() -> str:
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                _, _, val = line.partition(":")
                return val.strip()
    return platform.processor() or "unknown"


def _read_ram_total_mib() -> int:
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MemTotal:"):
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    return int(parts[1]) // 1024
    return 0


def _read_os_pretty_name() -> str:
    os_rel = Path("/etc/os-release")
    if os_rel.is_file():
        for line in os_rel.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.partition("=")[2].strip().strip('"')
    return platform.platform()


def _probe_cli_version(exe_name: str, args: tuple[str, ...]) -> str | None:
    exe = shutil.which(exe_name)
    if exe is None:
        return None
    try:
        proc = subprocess.run(  # noqa: S603
            [exe, *args],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
            shell=False,
        )
        out = (proc.stdout or proc.stderr).strip().splitlines()
        return out[0].strip() if out else None
    except OSError, subprocess.SubprocessError:
        return None


def detect_plantuml_status() -> str:
    """Classify local PlantUML availability accurately without calling remote servers."""
    for jar_cand in (Path("/usr/share/plantuml/plantuml.jar"), Path("/opt/plantuml/plantuml.jar")):
        if jar_cand.is_file():
            return "offline_jar_available"
    exe = shutil.which("plantuml")
    if exe is None:
        return "absent"
    try:
        content = Path(exe).read_text(encoding="utf-8", errors="ignore")
        if "plantuml.com" in content:
            return "remote_http_wrapper_blocked"
    except OSError:
        return "unreadable"
    return "local_executable"


def inspect_host_workstation() -> HostWorkstationSpec:
    """Gather empirical non-sensitive host hardware and toolchain readings."""
    return HostWorkstationSpec(
        cpu_model=_read_proc_cpu_model(),
        ram_total_mib=_read_ram_total_mib(),
        kernel_release=platform.release(),
        os_pretty_name=_read_os_pretty_name(),
        python_version=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        sqlite_version=sqlite3.sqlite_version,
        typst_version=_probe_cli_version("typst", ("--version",)),
        bwrap_version=_probe_cli_version("bwrap", ("--version",)),
        javac_version=_probe_cli_version("javac", ("-version",)),
        java_version=_probe_cli_version("java", ("-version",)),
        plantuml_status=detect_plantuml_status(),
        tesseract_available=shutil.which("tesseract") is not None,
    )
