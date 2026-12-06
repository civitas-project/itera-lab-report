"""Stateless worker runtime communicating solely through authenticated Authority API."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

from itera_lab_report.adapters.transport.worker_client import (
    AuthorityClientConfig,
    HttpAuthorityClient,
)
from itera_lab_report.contracts import ResultStatus
from itera_lab_report.contracts.envelopes import map_domain_error_to_exit_code
from itera_lab_report.contracts.worker import (
    ClaimLeaseRequest,
    LeaseHeartbeatRequest,
    PluginManifestContract,
    PluginTier,
    ResourceLimits,
    StageBlobResponse,
    SubmitAttemptOutcomeRequest,
)
from itera_lab_report.domain.errors import DomainError, ExitCode
from itera_lab_report.domain.values import canonical_sha256_hex
from itera_lab_report.infrastructure.clock import UuidIdGenerator
from itera_lab_report.plugins import BubblewrapSandboxRunner, PluginExecutionResult, PluginRegistry
from itera_lab_report.ports.isolation import SandboxExecutionSpec

if TYPE_CHECKING:
    from collections.abc import Mapping

    from itera_lab_report.contracts import ResultEnvelope
    from itera_lab_report.plugins import PluginInvocationContext
    from itera_lab_report.ports.clock import IdGeneratorPort
    from itera_lab_report.ports.isolation import SandboxRunnerPort
    from itera_lab_report.ports.transport import AuthorityTransportPort


@dataclass(frozen=True, slots=True)
class WorkerExecutionOutcome:
    """Summary returned after one isolated worker attempt execution."""

    claimed: bool
    attempt_id: str
    fence_token: int | None
    staged_artifacts: tuple[StageBlobResponse, ...]
    outcome_envelope: ResultEnvelope


class WorkerRuntime:
    """Stateless worker with zero direct DB/CAS access executing fenced leased attempts."""

    def __init__(
        self,
        *,
        worker_id: str,
        transport: AuthorityTransportPort,
        plugins: PluginRegistry,
        sandbox: SandboxRunnerPort | None = None,
        id_gen: IdGeneratorPort | None = None,
    ) -> None:
        self._worker_id = worker_id
        self._transport = transport
        self._plugins = plugins
        self._sandbox = sandbox
        self._id_gen = id_gen or UuidIdGenerator()

    def execute_leased_operation(
        self,
        *,
        operation_id: str,
        attempt_id: str,
        expected_operation_revision: int,
        plugin_id: str,
        work_root: Path,
        granted_capabilities: frozenset[str],
        lease_ttl_seconds: int = 30,
        inline_inputs: Mapping[str, bytes] | None = None,
        pre_submit_delay_seconds: float = 0.0,
    ) -> WorkerExecutionOutcome:
        """Claim lease -> fetch authorized inputs -> execute plugin -> heartbeat -> submit."""
        corr_id = self._id_gen.next_id("wcorr")
        claim_req = ClaimLeaseRequest(
            command_id=self._id_gen.next_id("claim"),
            correlation_id=corr_id,
            operation_id=operation_id,
            attempt_id=attempt_id,
            worker_id=self._worker_id,
            expected_operation_revision=expected_operation_revision,
            lease_ttl_seconds=lease_ttl_seconds,
        )
        rejected_env, lease = self._transport.claim_lease(claim_req)
        if lease is None:
            if rejected_env is None:
                raise DomainError(
                    "EXECUTION_FAILURE", "Lease claim returned neither error nor lease"
                )
            return WorkerExecutionOutcome(
                claimed=False,
                attempt_id=attempt_id,
                fence_token=None,
                staged_artifacts=(),
                outcome_envelope=rejected_env,
            )

        if lease.plugin_id and lease.plugin_id != plugin_id:
            raise DomainError(
                "POLICY_BLOCKER",
                f"Lease binds plugin {lease.plugin_id!r}, refusing caller-selected {plugin_id!r}",
            )

        staged_input_map: dict[str, bytes] = dict(inline_inputs or {})
        if lease.spec_ref is not None:
            spec_bytes = self._transport.download_blob(
                domain=lease.spec_ref["domain"],
                ref_id=lease.spec_ref["ref_id"],
            )
            if lease.spec_sha256:
                actual_sha = hashlib.sha256(spec_bytes).hexdigest()
                if actual_sha != lease.spec_sha256:
                    raise DomainError(
                        "SECURITY_ERROR",
                        f"Spec digest mismatch for operation {operation_id!r}: "
                        f"expected {lease.spec_sha256}, got {actual_sha}",
                    )
            staged_input_map["spec.json"] = spec_bytes

        # Continuous heartbeat for the whole execution window (not only after
        # the plugin returns): the thread renews the durable lease at TTL/3
        # and tracks the operation revision forward for the final submit.
        hb_state: dict[str, object] = {
            "active": True,
            "revision": lease.expected_operation_revision,
            "reason": "",
        }
        stop_hb = threading.Event()

        def _heartbeat_loop() -> None:
            interval = max(0.05, min(lease_ttl_seconds / 3.0, 5.0))
            while not stop_hb.wait(interval):
                try:
                    hb_resp = self._transport.heartbeat_lease(
                        LeaseHeartbeatRequest(
                            attempt_id=attempt_id,
                            fence_token=lease.fence_token,
                            worker_id=self._worker_id,
                            lease_ttl_seconds=lease_ttl_seconds,
                        )
                    )
                except (httpx.HTTPError, TimeoutError) as exc:
                    hb_state["active"] = False
                    hb_state["reason"] = f"heartbeat transport error: {exc}"
                    return
                if not hb_resp.active:
                    hb_state["active"] = False
                    hb_state["reason"] = hb_resp.reason
                    return
                if hb_resp.operation_revision is not None:
                    hb_state["revision"] = hb_resp.operation_revision

        hb_thread = threading.Thread(target=_heartbeat_loop, name="lease-heartbeat", daemon=True)
        hb_thread.start()
        try:
            attempt_dir = work_root / attempt_id
            plugin_res: PluginExecutionResult = self._plugins.invoke(
                plugin_id,
                lease.capability_name,
                attempt_id=attempt_id,
                operation_id=operation_id,
                granted_capabilities=granted_capabilities,
                input_bytes=staged_input_map,
                attempt_root=attempt_dir,
                sandbox=self._sandbox,
                expected_plugin_hash=lease.plugin_hash or None,
            )
            if pre_submit_delay_seconds > 0.0:
                stop_hb.wait(pre_submit_delay_seconds)
        finally:
            stop_hb.set()
            hb_thread.join(timeout=2.0)

        hb = self._transport.heartbeat_lease(
            LeaseHeartbeatRequest(
                attempt_id=attempt_id,
                fence_token=lease.fence_token,
                worker_id=self._worker_id,
                lease_ttl_seconds=lease_ttl_seconds,
            )
        )
        if hb.operation_revision is not None:
            hb_state["revision"] = hb.operation_revision
        if not hb.active or not hb_state["active"]:
            # Fenced/superseded while executing: still report via fenced endpoint for visibility
            hb_reason = hb.reason if not hb.active else str(hb_state.get("reason") or "inactive")
            outcome_req = SubmitAttemptOutcomeRequest(
                command_id=self._id_gen.next_id("submit"),
                correlation_id=corr_id,
                operation_id=operation_id,
                attempt_id=attempt_id,
                fence_token=lease.fence_token,
                expected_operation_revision=int(str(hb_state["revision"])),  # type: ignore[arg-type]
                outcome="failed",
                diagnostics=(f"Aborted on inactive lease heartbeat: {hb_reason}",),
                plugin_id=lease.plugin_id,
                plugin_hash=lease.plugin_hash,
            )
            env = self._transport.submit_attempt_outcome(outcome_req)
            return WorkerExecutionOutcome(
                claimed=True,
                attempt_id=attempt_id,
                fence_token=lease.fence_token,
                staged_artifacts=(),
                outcome_envelope=env,
            )

        staged_list: list[StageBlobResponse] = []
        for artifact_name, artifact_bytes in sorted(plugin_res.output_artifacts.items()):
            _ = artifact_name
            staged_list.append(
                self._transport.stage_blob(
                    artifact_bytes,
                    domain="workspace",
                    content_type="application/octet-stream",
                    scope_ref=lease.scope_ref or None,
                    purpose="artifact",
                    attempt_id=attempt_id,
                )
            )

        desired_outcome = (
            "verified"
            if plugin_res.outcome == "verified"
            else ("candidate" if plugin_res.outcome == "candidate" else "failed")
        )
        submit_req = SubmitAttemptOutcomeRequest(
            command_id=self._id_gen.next_id("submit"),
            correlation_id=corr_id,
            operation_id=operation_id,
            attempt_id=attempt_id,
            fence_token=lease.fence_token,
            expected_operation_revision=int(str(hb_state["revision"])),  # type: ignore[arg-type]
            outcome=desired_outcome,
            diagnostics=plugin_res.diagnostics,
            metadata={"staged_refs": [s.ref_id for s in staged_list]},
            artifact_refs=tuple(
                {"ref_id": s.ref_id, "domain": s.domain.value} for s in staged_list
            ),
            plugin_id=lease.plugin_id,
            plugin_hash=lease.plugin_hash,
        )
        try:
            env = self._transport.submit_attempt_outcome(submit_req)
        except (httpx.HTTPError, TimeoutError) as exc:
            raise DomainError(
                "OUTCOME_UNKNOWN",
                f"Transport interruption submitting outcome for attempt {attempt_id!r}: {exc}",
            ) from exc

        return WorkerExecutionOutcome(
            claimed=True,
            attempt_id=attempt_id,
            fence_token=lease.fence_token,
            staged_artifacts=tuple(staged_list),
            outcome_envelope=env,
        )


def _builtin_sandbox_echo_plugin(ctx: PluginInvocationContext) -> PluginExecutionResult:
    if ctx.sandbox is None:
        raise DomainError("POLICY_BLOCKER", "Sandbox runner required")
    script = (
        "import json, pathlib; "
        "spec = pathlib.Path('/inputs/spec.json').read_bytes() "
        "if pathlib.Path('/inputs/spec.json').exists() else b'{}'; "
        "out = {'attempt': 'ok', 'input_bytes': len(spec)}; "
        "pathlib.Path('/work/result.json').write_text(json.dumps(out), encoding='utf-8')"
    )
    res = ctx.sandbox.run(
        SandboxExecutionSpec(
            command=("/usr/bin/python3", "-I", "-c", script),
            work_dir=ctx.work_dir,
            ro_binds=((ctx.input_dir, "/inputs"),),
            limits=ctx.limits,
        )
    )
    if res.returncode != 0 or res.timed_out:
        return PluginExecutionResult(
            plugin_id="itera_lab_report.sandbox.echo",
            capability_name=ctx.capability_name,
            outcome="failed",
            diagnostics=(res.stderr.decode("utf-8", errors="replace"),),
        )
    out_bytes = (ctx.work_dir / "result.json").read_bytes()
    return PluginExecutionResult(
        plugin_id="itera_lab_report.sandbox.echo",
        capability_name=ctx.capability_name,
        outcome="verified",
        output_artifacts={"result.json": out_bytes},
    )


def worker_exit_code(outcome: WorkerExecutionOutcome) -> int:
    """Map a worker execution outcome to a process exit code (B9).

    Exit 0 only when the lease was claimed, the authority accepted the
    outcome, and the task reached a successful terminal state
    (verified/result_candidate). Every other path is nonzero and typed.
    """
    env = outcome.outcome_envelope
    if not outcome.claimed or env.status != ResultStatus.ACCEPTED:
        return int(_exit_code_for_status(env.status))
    task_state = str(env.data.get("task_state", ""))
    if task_state in ("verified", "result_candidate"):
        return int(ExitCode.SUCCESS)
    if task_state == "failed":
        return int(ExitCode.EXECUTION_FAILURE)
    if task_state == "outcome_unknown":
        return int(ExitCode.UNKNOWN_OUTCOME)
    return int(ExitCode.EXECUTION_FAILURE)


def _exit_code_for_status(status: ResultStatus) -> ExitCode:
    if status == ResultStatus.BLOCKED:
        return ExitCode.POLICY_BLOCKER
    if status == ResultStatus.CONFLICT:
        return ExitCode.REVISION_CONFLICT
    if status == ResultStatus.REJECTED:
        return ExitCode.INPUT_ERROR
    if status == ResultStatus.UNKNOWN:
        return ExitCode.UNKNOWN_OUTCOME
    return ExitCode.EXECUTION_FAILURE


def run_worker_cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ITERA Lab Report stateless worker runner")
    parser.add_argument("--url", required=True)
    parser.add_argument("--token-env", default="ITERA_LAB_REPORT_WORKER_TOKEN")
    parser.add_argument("--worker-id", required=True)
    parser.add_argument("--operation-id", required=True)
    parser.add_argument("--attempt-id", required=True)
    parser.add_argument("--expected-op-rev", type=int, required=True)
    parser.add_argument("--lease-ttl", type=int, default=30)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--pre-submit-delay", type=float, default=0.0)
    args = parser.parse_args(argv)

    # Consume token from env once and strip immediately so child subprocesses never see it
    token = os.environ.pop(args.token_env, "")
    if not token:
        print(json.dumps({"error": "missing worker bearer token env"}), file=sys.stderr)
        return 2

    plugins = PluginRegistry()
    manifest = PluginManifestContract(
        plugin_id="itera_lab_report.sandbox.echo",
        version="1.0.0",
        api_version="1.0.0",
        plugin_hash=canonical_sha256_hex({"id": "itera_lab_report.sandbox.echo", "v": "1.0.0"}),
        course_keys=("computer-networks", "database", "object-oriented-programming"),
        tier=PluginTier.TIER_1_ISOLATED,
        requested_capabilities=("produce", "verify"),
        resource_limits=ResourceLimits(max_wall_seconds=10.0, max_memory_mb=512),
    )
    plugins.register(manifest, _builtin_sandbox_echo_plugin)

    with HttpAuthorityClient(AuthorityClientConfig(base_url=args.url, bearer_token=token)) as cli:
        worker = WorkerRuntime(
            worker_id=args.worker_id,
            transport=cli,
            plugins=plugins,
            sandbox=BubblewrapSandboxRunner(),
        )
        try:
            outcome = worker.execute_leased_operation(
                operation_id=args.operation_id,
                attempt_id=args.attempt_id,
                expected_operation_revision=args.expected_op_rev,
                plugin_id="itera_lab_report.sandbox.echo",
                work_root=Path(args.work_dir),
                granted_capabilities=frozenset({"produce", "verify"}),
                lease_ttl_seconds=args.lease_ttl,
                pre_submit_delay_seconds=args.pre_submit_delay,
            )
        except DomainError as exc:
            print(
                json.dumps({"error": exc.code, "reason": exc.message}),
                file=sys.stderr,
                flush=True,
            )
            return int(map_domain_error_to_exit_code(exc.code))
        except httpx.HTTPError as exc:
            print(
                json.dumps({"error": "OUTCOME_UNKNOWN", "reason": str(exc)}),
                file=sys.stderr,
                flush=True,
            )
            return int(ExitCode.UNKNOWN_OUTCOME)
        print(
            json.dumps(
                {
                    "claimed": outcome.claimed,
                    "attempt_id": outcome.attempt_id,
                    "fence_token": outcome.fence_token,
                    "status": outcome.outcome_envelope.status.value,
                }
            ),
            flush=True,
        )
        return worker_exit_code(outcome)


if __name__ == "__main__":
    raise SystemExit(run_worker_cli())
