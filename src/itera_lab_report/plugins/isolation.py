"""Fail-closed Linux bubblewrap + prlimit sandbox runner."""

from __future__ import annotations

import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.ports.isolation import SandboxExecutionResult, SandboxExecutionSpec

if TYPE_CHECKING:
    from itera_lab_report.contracts.worker import ResourceLimits


def validate_sandbox_prereqs(*, allow_network: bool = False) -> tuple[str, str | None]:
    """Fail-closed verification that Linux bubblewrap isolation is available."""
    if sys.platform != "linux":
        raise DomainError(
            "POLICY_BLOCKER",
            f"Sandboxed isolation requires Linux namespaces/bubblewrap (host={sys.platform})",
        )
    if allow_network:
        raise DomainError(
            "SECURITY_ERROR",
            "Networked sandbox execution is blocked unless an explicit audited policy permits it",
        )
    bwrap_exe = shutil.which("bwrap")
    if bwrap_exe is None:
        raise DomainError(
            "TOOL_MISSING",
            "Required sandbox binary 'bwrap' (bubblewrap) was not found; fail-closed",
        )
    prlimit_exe = shutil.which("prlimit")
    if prlimit_exe is None:
        # Resource limits are part of the sandbox contract: running without
        # prlimit would silently drop CPU/file-size/memory enforcement.
        raise DomainError(
            "TOOL_MISSING",
            "Required sandbox binary 'prlimit' was not found; fail-closed",
        )
    return bwrap_exe, prlimit_exe


class BubblewrapSandboxRunner:
    """Executes plugin or tool commands inside a clean Linux bubblewrap namespace."""

    def __init__(self, *, bwrap_path: str | None = None, prlimit_path: str | None = None) -> None:
        self._explicit_bwrap = bwrap_path
        self._explicit_prlimit = prlimit_path

    def run(self, spec: SandboxExecutionSpec) -> SandboxExecutionResult:
        """Execute ``spec.command`` with unshared namespaces, cleared env, and prlimit caps."""
        if not spec.command:
            raise DomainError("VALIDATION_ERROR", "Sandbox command cannot be empty")
        if self._explicit_bwrap is not None:
            if sys.platform != "linux":
                raise DomainError(
                    "POLICY_BLOCKER",
                    f"Bubblewrap requires Linux (got {sys.platform})",
                )
            if spec.limits.allow_network:
                raise DomainError(
                    "SECURITY_ERROR",
                    "Networked sandbox execution is blocked unless explicitly audited",
                )
            explicit_path = Path(self._explicit_bwrap)
            if not explicit_path.is_file():
                raise DomainError(
                    "TOOL_MISSING",
                    f"Explicit bubblewrap binary not found: {explicit_path}",
                )
            bwrap_exe = self._explicit_bwrap
            # IMP-13: explicit-bwrap path must not silently drop prlimit.
            prlimit_exe = self._explicit_prlimit or shutil.which("prlimit")
            if prlimit_exe is None or not Path(prlimit_exe).is_file():
                raise DomainError(
                    "TOOL_MISSING",
                    "Required sandbox binary 'prlimit' was not found; fail-closed",
                )
        else:
            bwrap_exe, prlimit_exe = validate_sandbox_prereqs(
                allow_network=spec.limits.allow_network
            )

        work_dir = spec.work_dir.resolve()
        work_dir.mkdir(parents=True, exist_ok=True)

        argv = _build_bwrap_argv(
            bwrap_exe=bwrap_exe,
            prlimit_exe=prlimit_exe,
            work_dir=work_dir,
            spec=spec,
            limits=spec.limits,
        )
        max_bytes = spec.limits.max_output_bytes
        return self._run_bounded(argv, spec.stdin_bytes, max_bytes, spec.limits.max_wall_seconds)

    def _run_bounded(
        self, argv: list[str], stdin_bytes: bytes, max_bytes: int, timeout: float
    ) -> SandboxExecutionResult:
        """Run with streaming capped readers: host memory stays bounded by
        ``max_bytes`` per stream no matter how much the payload emits; the
        remainder is drained and discarded, flagged via ``truncated``."""
        proc = subprocess.Popen(  # noqa: S603
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
        )
        buffers: dict[str, bytearray] = {"stdout": bytearray(), "stderr": bytearray()}
        truncated_flags: dict[str, bool] = {"stdout": False, "stderr": False}

        def _drain(stream: object, key: str) -> None:
            raw = stream  # type: ignore[assignment]
            try:
                while True:
                    chunk = raw.read(65536)  # type: ignore[attr-defined]
                    if not chunk:
                        return
                    buf = buffers[key]
                    remaining = max_bytes - len(buf)
                    if remaining > 0:
                        buf.extend(chunk[:remaining])
                    if len(chunk) > remaining:
                        truncated_flags[key] = True
            except OSError, ValueError:
                return

        threads = [
            threading.Thread(target=_drain, args=(proc.stdout, "stdout"), daemon=True),
            threading.Thread(target=_drain, args=(proc.stderr, "stderr"), daemon=True),
        ]
        for thread in threads:
            thread.start()

        def _feed_stdin() -> None:
            try:
                if proc.stdin is not None:
                    proc.stdin.write(stdin_bytes)
                    proc.stdin.close()
            except OSError, ValueError:
                pass

        feed_thread = threading.Thread(target=_feed_stdin, daemon=True)
        feed_thread.start()
        timed_out = False
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.kill()
            proc.wait()
        feed_thread.join(timeout=2.0)
        for thread in threads:
            thread.join(timeout=2.0)
        stdout = bytes(buffers["stdout"])
        stderr = bytes(buffers["stderr"])
        truncated = truncated_flags["stdout"] or truncated_flags["stderr"]
        if timed_out:
            stderr += b"\nSandbox timeout exceeded"
            return SandboxExecutionResult(
                returncode=124,
                stdout=stdout,
                stderr=stderr,
                timed_out=True,
                truncated=truncated,
                sandbox_kind="bubblewrap",
            )
        return SandboxExecutionResult(
            returncode=proc.returncode if proc.returncode is not None else 1,
            stdout=stdout,
            stderr=stderr,
            timed_out=False,
            truncated=truncated,
            sandbox_kind="bubblewrap",
        )


def _build_bwrap_argv(
    *,
    bwrap_exe: str,
    prlimit_exe: str | None,
    work_dir: Path,
    spec: SandboxExecutionSpec,
    limits: ResourceLimits,
) -> list[str]:
    argv = [
        bwrap_exe,
        "--unshare-all",
        "--die-with-parent",
        "--cap-drop",
        "ALL",
        "--clearenv",
        "--ro-bind",
        "/usr",
        "/usr",
    ]
    for link_path, target in (("/bin", "usr/bin"), ("/lib", "usr/lib")):
        host_entry = Path(link_path)
        if host_entry.is_symlink():
            argv.extend(["--symlink", target, link_path])
        elif host_entry.is_dir():
            argv.extend(["--ro-bind", link_path, link_path])

    # /lib64's target is distro-specific: usr/lib on Arch/Void, usr/lib64 on
    # Debian/Ubuntu (multiarch, where the ld-linux interpreter lives under
    # usr/lib/x86_64-linux-gnu). Hardcoding usr/lib makes execvp fail with
    # ENOENT inside the sandbox on Ubuntu even when the binary exists on the
    # host, so recreate the host's own symlink target verbatim.
    lib64_host = Path("/lib64")
    if lib64_host.is_symlink():
        argv.extend(["--symlink", str(lib64_host.readlink()), "/lib64"])
    elif lib64_host.is_dir():
        argv.extend(["--ro-bind", "/lib64", "/lib64"])

    for etc_file in ("/etc/ld.so.cache", "/etc/alternatives", "/etc/ssl/certs"):
        if Path(etc_file).exists():
            argv.extend(["--ro-bind", etc_file, etc_file])

    # Dedicated ephemeral tmpfs inside unshared mount namespace, never host /tmp
    guest_tmp_dir = "/tmp"  # noqa: S108
    argv.extend(["--proc", "/proc", "--dev", "/dev", "--tmpfs", guest_tmp_dir])
    argv.extend(["--bind", str(work_dir), "/work", "--chdir", "/work"])

    for host_src, guest_dst in spec.ro_binds:
        resolved_src = host_src.resolve()
        if not resolved_src.exists():
            raise DomainError(
                "VALIDATION_ERROR",
                f"Sandbox ro_bind source does not exist: {resolved_src}",
            )
        if not guest_dst.startswith("/") or ".." in Path(guest_dst).parts:
            raise DomainError(
                "SECURITY_ERROR",
                f"Invalid sandbox mount target: {guest_dst!r}",
            )
        argv.extend(["--ro-bind", str(resolved_src), guest_dst])

    path_env = spec.env_overrides.get("PATH", "/usr/bin:/bin")
    env_map = {
        "PATH": path_env,
        "HOME": "/work",
        "TMPDIR": guest_tmp_dir,
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }
    for key, val in sorted(spec.env_overrides.items()):
        if key != "PATH":
            env_map[key] = val

    for key, val in env_map.items():
        argv.extend(["--setenv", key, val])

    inner_cmd = list(spec.command)
    if prlimit_exe is not None:
        cpu_sec = max(1, int(limits.max_wall_seconds) + 1)
        fsize_bytes = max(limits.max_output_bytes * 4, 16 * 1024 * 1024)
        pr_args = [
            "/usr/bin/prlimit",
            f"--cpu={cpu_sec}",
            f"--nofile={limits.max_open_files}",
            f"--fsize={fsize_bytes}",
        ]
        if limits.enforce_address_space:
            mem_bytes = limits.max_memory_mb * 1024 * 1024
            pr_args.append(f"--as={mem_bytes}")
        pr_args.append("--")
        inner_cmd = [*pr_args, *inner_cmd]

    argv.extend(inner_cmd)
    return argv
