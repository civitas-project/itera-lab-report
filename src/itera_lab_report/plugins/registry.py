"""Plugin manifest compatibility check, lifecycle management, and capability broker."""

from __future__ import annotations

import platform
import shutil
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

from itera_lab_report.contracts.worker import PluginManifestContract, PluginTier, ResourceLimits
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ids import SchemaVersion
from itera_lab_report.domain.values import freeze_value

if TYPE_CHECKING:
    from itera_lab_report.ports.isolation import SandboxRunnerPort

PLUGIN_API_VERSION = SchemaVersion(1, 0, 0)

_EMPTY_TOOLS: Mapping[str, str] = MappingProxyType({})
_EMPTY_BYTES: Mapping[str, bytes] = MappingProxyType({})


def current_host_platform() -> str:
    """Return canonical platform tuple key such as ``linux-x86_64``."""
    sys_name = platform.system().lower()
    machine = platform.machine().lower()
    return f"{sys_name}-{machine}"


@dataclass(frozen=True, slots=True)
class PluginInvocationContext:
    """Isolated per-attempt context supplied to a plugin handler by CapabilityBroker."""

    attempt_id: str
    operation_id: str
    capability_name: str
    tier: PluginTier
    input_dir: Path
    work_dir: Path
    sandbox: SandboxRunnerPort | None
    declared_tools: Mapping[str, str] = field(default_factory=lambda: _EMPTY_TOOLS)
    limits: ResourceLimits = field(default_factory=ResourceLimits)
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def should_cancel(self) -> bool:
        """Cooperative cancellation poll for trusted native (tier-0) handlers."""
        return self.cancel_event.is_set()


@dataclass(frozen=True, slots=True)
class PluginExecutionResult:
    """Structured non-sensitive output produced by an authorized plugin invocation."""

    plugin_id: str
    capability_name: str
    outcome: str
    output_artifacts: Mapping[str, bytes] = field(default_factory=lambda: _EMPTY_BYTES)
    diagnostics: tuple[str, ...] = ()
    telemetry: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        object.__setattr__(self, "output_artifacts", MappingProxyType(dict(self.output_artifacts)))
        frozen_tel = freeze_value(self.telemetry)
        if not isinstance(frozen_tel, Mapping):
            raise TypeError("telemetry must be a mapping")
        object.__setattr__(self, "telemetry", frozen_tel)


type PluginHandler = Callable[[PluginInvocationContext], PluginExecutionResult]


@dataclass(frozen=True, slots=True)
class _RegisteredPlugin:
    manifest: PluginManifestContract
    handler: PluginHandler
    enabled: bool = True
    revoked_reason: str | None = None


def _validate_api_compatibility(api_version_str: str) -> None:
    parsed = SchemaVersion.parse(api_version_str)
    if parsed.major != PLUGIN_API_VERSION.major or parsed.minor > PLUGIN_API_VERSION.minor:
        raise DomainError(
            "PLUGIN_INCOMPATIBLE",
            f"Plugin API {api_version_str!r} incompatible with host {PLUGIN_API_VERSION}",
        )


_MAX_PLUGIN_INPUT_BYTES = 128 * 1024 * 1024


def _materialize_isolated_inputs(input_dir: Path, input_bytes: Mapping[str, bytes]) -> None:
    total_bytes = sum(len(raw) for raw in input_bytes.values())
    if total_bytes > _MAX_PLUGIN_INPUT_BYTES:
        raise DomainError(
            "VALIDATION_ERROR",
            f"Plugin inputs exceed {_MAX_PLUGIN_INPUT_BYTES} byte cap ({total_bytes})",
        )
    input_dir.mkdir(parents=True, exist_ok=True)
    base = input_dir.resolve()
    for rel_name, raw in sorted(input_bytes.items()):
        rel = Path(rel_name)
        if rel.is_absolute() or ".." in rel.parts or not rel_name.strip():
            raise DomainError("SECURITY_ERROR", f"Invalid staged input filename: {rel_name!r}")
        dest = (base / rel).resolve()
        if not dest.is_relative_to(base):
            raise DomainError("SECURITY_ERROR", f"Input path escapes sandbox root: {rel_name!r}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)


class PluginRegistry:
    """Registers, validates, revokes, and capability-brokers course/tool plugins."""

    # Hard cap on threads that ignored cooperative cancellation (closure C5):
    # beyond this the process must be retired rather than accumulating more.
    _MAX_ABANDONED_TIER0 = 4

    def __init__(self, *, host_platform: str | None = None) -> None:
        self._plugins: dict[str, _RegisteredPlugin] = {}
        self._host_platform = host_platform or current_host_platform()
        self._abandoned: list[tuple[threading.Thread, Path]] = []
        self._abandoned_lock = threading.Lock()

    def _live_abandoned(self) -> list[tuple[threading.Thread, Path]]:
        with self._abandoned_lock:
            self._abandoned = [(t, root) for t, root in self._abandoned if t.is_alive()]
            return list(self._abandoned)

    def register(
        self,
        manifest: PluginManifestContract,
        handler: PluginHandler,
        *,
        expected_hash: str | None = None,
    ) -> None:
        """Validate manifest API compatibility, platform, and optional pin hash before install."""
        _validate_api_compatibility(manifest.api_version)
        if expected_hash is not None and manifest.plugin_hash != expected_hash:
            raise DomainError(
                "SECURITY_ERROR",
                f"Plugin {manifest.plugin_id!r} hash mismatch: "
                f"expected {expected_hash!r}, got {manifest.plugin_hash!r}",
            )
        if self._host_platform not in manifest.supported_platforms:
            raise DomainError(
                "POLICY_BLOCKER",
                f"Plugin {manifest.plugin_id!r} does not support platform {self._host_platform!r}",
            )
        self._plugins[manifest.plugin_id] = _RegisteredPlugin(
            manifest=manifest,
            handler=handler,
        )

    def revoke(self, plugin_id: str, *, reason: str) -> None:
        """Immediately revoke a plugin so future invocations fail closed."""
        entry = self._plugins.get(plugin_id)
        if entry is None:
            raise DomainError("NOT_FOUND", f"Unknown plugin {plugin_id!r}")
        self._plugins[plugin_id] = _RegisteredPlugin(
            manifest=entry.manifest,
            handler=entry.handler,
            enabled=False,
            revoked_reason=reason,
        )

    def list_manifests(self) -> tuple[PluginManifestContract, ...]:
        """Return manifests sorted by plugin_id."""
        return tuple(self._plugins[k].manifest for k in sorted(self._plugins))

    def get_manifest(self, plugin_id: str) -> PluginManifestContract:
        entry = self._plugins.get(plugin_id)
        if entry is None:
            raise DomainError("NOT_FOUND", f"Unknown plugin {plugin_id!r}")
        return entry.manifest

    def find_for_course(self, course_key: str) -> tuple[PluginManifestContract, ...]:
        """Return active manifests supporting ``course_key``."""
        return tuple(
            self._plugins[k].manifest
            for k in sorted(self._plugins)
            if self._plugins[k].enabled and course_key in self._plugins[k].manifest.course_keys
        )

    def invoke(
        self,
        plugin_id: str,
        capability_name: str,
        *,
        attempt_id: str,
        operation_id: str,
        granted_capabilities: frozenset[str],
        input_bytes: Mapping[str, bytes],
        attempt_root: Path,
        sandbox: SandboxRunnerPort | None = None,
        expected_plugin_hash: str | None = None,
    ) -> PluginExecutionResult:
        """Invoke a capability via least-privilege broker and tier-appropriate sandbox."""
        entry = self._plugins.get(plugin_id)
        if entry is None:
            raise DomainError("NOT_FOUND", f"Unknown plugin {plugin_id!r}")
        if not entry.enabled or entry.revoked_reason is not None:
            reason = entry.revoked_reason or "disabled"
            raise DomainError("POLICY_BLOCKER", f"Plugin {plugin_id!r} unavailable: {reason}")

        manifest = entry.manifest
        if expected_plugin_hash is not None and manifest.plugin_hash != expected_plugin_hash:
            raise DomainError(
                "SECURITY_ERROR",
                f"Plugin {plugin_id!r} hash mismatch: expected {expected_plugin_hash!r}, "
                f"got {manifest.plugin_hash!r}",
            )
        if capability_name not in manifest.requested_capabilities:
            raise DomainError(
                "UNAUTHORIZED",
                f"Plugin {plugin_id!r} did not declare capability {capability_name!r}",
            )
        if capability_name not in granted_capabilities:
            raise DomainError(
                "UNAUTHORIZED",
                f"Capability {capability_name!r} is not granted for this attempt",
            )
        if manifest.tier != PluginTier.TIER_0_NATIVE and sandbox is None:
            raise DomainError(
                "POLICY_BLOCKER",
                f"Plugin {plugin_id!r} (tier={manifest.tier.value}) requires an active sandbox",
            )

        # A timed-out tier-0 thread may still write into its work dir: never
        # reset/reuse that attempt root while it lives (closure C5).
        for _thread, root in self._live_abandoned():
            if root.resolve() == attempt_root.resolve():
                raise DomainError(
                    "POLICY_BLOCKER",
                    "Attempt root is poisoned by a still-running timed-out "
                    "tier-0 handler; use a fresh attempt root",
                )
        if len(self._live_abandoned()) >= self._MAX_ABANDONED_TIER0:
            raise DomainError(
                "POLICY_BLOCKER",
                "Too many abandoned tier-0 threads; retire this process",
            )
        input_dir = attempt_root / "inputs"
        work_dir = attempt_root / "work"
        if input_dir.exists():
            shutil.rmtree(input_dir)
        if work_dir.exists():
            shutil.rmtree(work_dir)
        _materialize_isolated_inputs(input_dir, input_bytes)
        work_dir.mkdir(parents=True, exist_ok=True)

        ctx = PluginInvocationContext(
            attempt_id=attempt_id,
            operation_id=operation_id,
            capability_name=capability_name,
            tier=manifest.tier,
            input_dir=input_dir,
            work_dir=work_dir,
            sandbox=sandbox,
            declared_tools=MappingProxyType(dict(manifest.declared_tools)),
            limits=manifest.resource_limits,
        )
        # All handlers run under the declared wall-clock budget with a
        # bounded join, then cooperative cancellation (IMP-13: tier>=1
        # handlers are wrapped too; their sandbox subprocess keeps its own
        # timeout). A handler that ignores cancellation cannot be stopped
        # in-process: its result is discarded, its attempt root poisoned
        # against reuse while it lives, and abandoned threads hard-capped.
        # Tier-0 remains trusted-native only; untrusted payloads use tier>=1.
        call_box: dict[str, object] = {}

        def _call_handler() -> None:
            try:
                call_box["result"] = entry.handler(ctx)
            except BaseException as exc:  # noqa: BLE001 - mapped below
                call_box["error"] = exc

        worker_thread = threading.Thread(target=_call_handler, daemon=True)
        worker_thread.start()
        worker_thread.join(timeout=manifest.resource_limits.max_wall_seconds)
        if worker_thread.is_alive():
            ctx.cancel_event.set()
            worker_thread.join(timeout=0.25)
            tier_label = manifest.tier.value
            if not worker_thread.is_alive():
                return PluginExecutionResult(
                    plugin_id=plugin_id,
                    capability_name=capability_name,
                    outcome="failed",
                    diagnostics=(
                        f"{tier_label} handler exceeded wall-clock limit "
                        f"({manifest.resource_limits.max_wall_seconds}s); "
                        "cooperatively cancelled",
                    ),
                )
            with self._abandoned_lock:
                self._abandoned.append((worker_thread, attempt_root))
            return PluginExecutionResult(
                plugin_id=plugin_id,
                capability_name=capability_name,
                outcome="failed",
                diagnostics=(
                    f"{tier_label} handler exceeded wall-clock limit "
                    f"({manifest.resource_limits.max_wall_seconds}s); "
                    "cancellation requested but thread not stopped; "
                    "result discarded and attempt root poisoned",
                ),
            )
        error = call_box.get("error")
        if isinstance(error, DomainError):
            return PluginExecutionResult(
                plugin_id=plugin_id,
                capability_name=capability_name,
                outcome="failed",
                diagnostics=(f"{error.code}: {error.message}",),
            )
        if isinstance(error, (ValueError, KeyError, TypeError)):
            return PluginExecutionResult(
                plugin_id=plugin_id,
                capability_name=capability_name,
                outcome="failed",
                diagnostics=(f"Malformed plugin input or handler failure: {error}",),
            )
        if error is not None:
            raise error  # type: ignore[misc]
        result = call_box.get("result")
        if not isinstance(result, PluginExecutionResult):
            raise TypeError("Plugin handler returned no PluginExecutionResult")
        return result
