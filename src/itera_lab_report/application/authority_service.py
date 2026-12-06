"""Single-authority command & query application gateway."""

from __future__ import annotations

from typing import TYPE_CHECKING

from itera_lab_report.contracts.envelopes import (
    CommandRequest,
    DiagnosticRecord,
    ResultEnvelope,
    ResultStatus,
    map_domain_error_to_status,
    to_domain_command,
)
from itera_lab_report.domain.commands import CommandKind
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.scopes import authorize_report_read
from itera_lab_report.domain.values import ActorRole, thaw_value

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from itera_lab_report.domain.ids import ProtectedRef, ProtectionDomain
    from itera_lab_report.domain.state import CanonicalState
    from itera_lab_report.ports.clock import ClockPort, IdGeneratorPort
    from itera_lab_report.ports.store import (
        ErasureRecord,
        EventStorePort,
        GcReport,
        ProtectedStorePort,
        StagedBlobResult,
    )


class AuthorityService:
    """Routes all mutating commands and reads through one transactional authority."""

    def __init__(
        self,
        event_store: EventStorePort,
        protected_store: ProtectedStorePort,
        clock: ClockPort,
        id_gen: IdGeneratorPort,
    ) -> None:
        self._event_store = event_store
        self._protected_store = protected_store
        self._clock = clock
        self._id_gen = id_gen
        self._read_state_cache: tuple[tuple[str, int], CanonicalState] | None = None

    def submit_command(
        self,
        request: CommandRequest,
        *,
        authenticated_actor_ref: str,
        authenticated_actor_role: ActorRole | None = None,
        pre_commit_hook: Callable[[], None] | None = None,
    ) -> ResultEnvelope:
        """Validate DTO, bind server-derived actor identity, and execute atomically."""
        try:
            cmd = to_domain_command(
                request,
                authenticated_actor_ref=authenticated_actor_ref,
                authenticated_actor_role=authenticated_actor_role,
            )
            commit = self._event_store.execute_command(
                cmd,
                occurred_at_utc=self._clock.now_utc_iso(),
                id_gen=self._id_gen,
                pre_commit_hook=pre_commit_hook,
            )
            raw_plain = thaw_value(commit.result_data)
            plain_data: dict[str, object] = {}
            if isinstance(raw_plain, dict):
                raw_dict: dict[object, object] = raw_plain
                plain_data = {str(k): v for k, v in raw_dict.items()}
            return ResultEnvelope(
                request_id=request.command_id,
                status=ResultStatus.ACCEPTED,
                committed_revisions=dict(commit.committed_revisions),
                projection_watermark=commit.projection_watermark,
                data=plain_data,
            )
        except DomainError as exc:
            status = map_domain_error_to_status(exc.code)
            diag = DiagnosticRecord(
                code=exc.code,
                severity="error",
                reason=exc.message,
                retryable=exc.code == "REVISION_CONFLICT",
            )
            blockers = (exc.message,) if status == ResultStatus.BLOCKED else ()
            return ResultEnvelope(
                request_id=request.command_id,
                status=status,
                projection_watermark=self._event_store.get_projection_watermark(),
                diagnostics=(diag,),
                blockers=blockers,
            )

    def stage_protected_bytes(
        self,
        data: bytes,
        *,
        domain: ProtectionDomain,
        content_type: str,
        pin_ttl_seconds: int = 300,
        staged_by_actor: str = "",
        staged_scope_ref: str = "",
    ) -> StagedBlobResult:
        """Stage sensitive or workspace bytes into CAS before referencing in commands."""
        return self._protected_store.stage_bytes(
            data,
            domain=domain,
            content_type=content_type,
            now_utc=self._clock.now_utc_iso(),
            pin_ttl_seconds=pin_ttl_seconds,
            staged_by_actor=staged_by_actor,
            staged_scope_ref=staged_scope_ref,
        )

    def read_protected_bytes(self, ref: ProtectedRef) -> bytes:
        """Read and verify CAS bytes by ProtectedRef."""
        return self._protected_store.read_bytes(ref)

    def run_cas_gc(self, *, dry_run: bool = True) -> GcReport:
        """Execute pin-aware CAS mark-and-sweep garbage collection."""
        return self._protected_store.garbage_collect(
            now_utc=self._clock.now_utc_iso(),
            dry_run=dry_run,
        )

    def erase_ref_fully(
        self,
        ref: ProtectedRef,
        *,
        actor_ref: str,
        workspace_id: str,
        command_id: str | None = None,
        correlation_id: str | None = None,
    ) -> ErasureRecord:
        """Unified recoverable erasure: domain event + CAS deletion + barrier.

        For referenced refs the ERASE_PROTECTED_PAYLOAD event commits first
        (workspace-bound, grant-checked); CAS physical erasure follows and is
        idempotent. A crash between the two is completed by
        ``reconcile_erasure_barriers`` on startup. Staged-only refs (not yet
        referenced) go straight to CAS erasure, which still records a
        persistent restore barrier.
        """
        state = self.replay_canonical_state()
        if ref.ref_id not in state.erased_ref_ids:
            referenced = (
                any(ev.protected_ref.ref_id == ref.ref_id for ev in state.evidences.values())
                or any(
                    op.spec_ref is not None and op.spec_ref.ref_id == ref.ref_id
                    for op in state.operations.values()
                )
                or any(
                    ref.ref_id in (rel.manifest_ref.ref_id, rel.package_ref.ref_id)
                    for rel in state.releases.values()
                )
            )
            if referenced:
                privacy_stream = f"privacy:{workspace_id}"
                res = self.submit_command(
                    CommandRequest(
                        command_id=command_id or f"erase_{ref.ref_id}",
                        correlation_id=correlation_id or f"erase_corr_{ref.ref_id}",
                        scope_ref=f"ws/{workspace_id}",
                        expected_revisions={
                            privacy_stream: state.stream_revisions.get(privacy_stream, 0)
                        },
                        command_kind=CommandKind.ERASE_PROTECTED_PAYLOAD,
                        payload={"ref_id": ref.ref_id, "workspace_id": workspace_id},
                    ),
                    authenticated_actor_ref=actor_ref,
                )
                if res.status != ResultStatus.ACCEPTED:
                    code = res.diagnostics[0].code if res.diagnostics else "EXECUTION_FAILURE"
                    reason = (
                        res.diagnostics[0].reason if res.diagnostics else "Erasure command rejected"
                    )
                    raise DomainError(code, reason)
        return self._protected_store.erase_payload(ref, now_utc=self._clock.now_utc_iso())

    def erase_protected_ref(
        self,
        ref: ProtectedRef,
        *,
        actor_ref: str | None = None,
        workspace_id: str | None = None,
        command_id: str | None = None,
        correlation_id: str | None = None,
    ) -> ErasureRecord:
        """Erase a ref; with actor+workspace this is the unified lifecycle above."""
        if actor_ref is not None and workspace_id is not None:
            return self.erase_ref_fully(
                ref,
                actor_ref=actor_ref,
                workspace_id=workspace_id,
                command_id=command_id,
                correlation_id=correlation_id,
            )
        return self._protected_store.erase_payload(ref, now_utc=self._clock.now_utc_iso())

    def reconcile_erasure_barriers(self) -> int:
        """Finish CAS deletions for refs the event log already marks erased."""
        state = self.replay_canonical_state()
        if not state.erased_ref_ids:
            return 0
        return self._protected_store.reconcile_erased_refs(
            state.erased_ref_ids, now_utc=self._clock.now_utc_iso()
        )

    def replay_canonical_state(self) -> CanonicalState:
        """Return full event-replayed state."""
        return self._event_store.replay_state()

    def verify_projections(self) -> bool:
        """Verify live projection rows match complete event replay."""
        return self._event_store.verify_projections_match_replay()

    def rebuild_projections(self) -> int:
        """Rebuild all projections from events."""
        return self._event_store.rebuild_projections()

    def _authorize_report_read(self, report_id: str, actor_ref: str | None) -> None:
        """Enforce scoped read authorization when an actor identity is supplied.

        ``actor_ref=None`` is the trusted in-process path (local bundle
        holders already possess full authority); every transport boundary
        (HTTP/MCP/remote SDK) must pass the authenticated actor.
        """
        if actor_ref is None:
            return
        # Cache replay by storage identity + projection watermark (U1):
        # repeated queries at the same generation/watermark reuse the
        # immutable snapshot instead of replaying per call.
        watermark = self._event_store.get_projection_watermark()
        identity_fn = getattr(self._event_store, "storage_identity", None)
        identity = str(identity_fn()) if callable(identity_fn) else ""
        cache_key = (identity, watermark)
        if self._read_state_cache is not None and self._read_state_cache[0] == cache_key:
            state = self._read_state_cache[1]
        else:
            state = self.replay_canonical_state()
            self._read_state_cache = (cache_key, state)
        rep = state.reports.get(report_id)
        if rep is None:
            return  # not-found semantics preserved by callers
        report_scope = (
            f"ws/{rep.workspace_id}/sem/{rep.semester_id}/"
            f"course/{rep.course_instance_id}/report/{rep.report_id}"
        )
        authorize_report_read(
            state.grants,
            actor_ref=actor_ref,
            report_scope=report_scope,
            now_utc=self._clock.now_utc_iso(),
        )

    def get_report(
        self, report_id: str, *, actor_ref: str | None = None
    ) -> Mapping[str, object] | None:
        self._authorize_report_read(report_id, actor_ref)
        return self._event_store.query_report_projection(report_id)

    def get_report_tasks(
        self, report_id: str, *, actor_ref: str | None = None
    ) -> tuple[Mapping[str, object], ...]:
        self._authorize_report_read(report_id, actor_ref)
        return self._event_store.query_tasks_for_report(report_id)

    def get_report_gaps(
        self, report_id: str, *, actor_ref: str | None = None
    ) -> tuple[Mapping[str, object], ...]:
        self._authorize_report_read(report_id, actor_ref)
        return self._event_store.query_gaps_for_report(report_id)

    def get_report_decisions(
        self, report_id: str, *, actor_ref: str | None = None
    ) -> tuple[Mapping[str, object], ...]:
        self._authorize_report_read(report_id, actor_ref)
        return self._event_store.query_decisions_for_report(report_id)

    def get_report_overview(
        self,
        report_id: str,
        *,
        actor_ref: str | None = None,
        changes_since_position: int = 0,
        max_events: int = 25,
        max_bytes: int = 65536,
    ) -> dict[str, object]:
        """Report-scoped bounded overview shared by local, HTTP, and remote SDK paths.

        Event deltas are filtered to this report, payloads are redacted for
        sensitive keys, and both an event-count and an encoded-byte budget
        bound the delta (continuation via ``next_changes_since_position``).
        """
        import json

        from itera_lab_report.domain.errors import DomainError
        from itera_lab_report.domain.values import thaw_value

        self._authorize_report_read(report_id, actor_ref)
        rep = self._event_store.query_report_projection(report_id)
        if rep is None:
            raise DomainError("NOT_FOUND", f"Unknown report {report_id!r}")
        tasks = [dict(t) for t in self._event_store.query_tasks_for_report(report_id)]
        gaps = [dict(g) for g in self._event_store.query_gaps_for_report(report_id)]
        decisions = [dict(d) for d in self._event_store.query_decisions_for_report(report_id)]
        events = self._event_store.list_events(
            after_position=changes_since_position,
            limit=max_events + 1,
            report_id=report_id,
        )
        truncated = len(events) > max_events

        def _redact(value: object) -> object:
            sensitive = {"nim", "student_name", "personal_data", "secret", "token", "password"}
            if isinstance(value, dict):
                return {
                    str(k): ("[redacted]" if str(k).lower() in sensitive else _redact(v))
                    for k, v in value.items()
                }
            if isinstance(value, (list, tuple)):
                return [_redact(v) for v in value]
            return value

        # IMP-14: the byte budget covers the WHOLE overview payload, not
        # only event deltas. Tasks are essential and never truncated;
        # gaps/decisions yield first (from the end), then event deltas.
        open_gaps = [g for g in gaps if str(g.get("status")) == "open"]
        pending_decs = [d for d in decisions if str(d.get("status")) == "pending"]

        def _base_size() -> int:
            return len(
                json.dumps(
                    {
                        "tasks": tasks,
                        "open_gaps": open_gaps,
                        "pending_decisions": pending_decs,
                    },
                    default=str,
                ).encode("utf-8")
            )

        while _base_size() > max_bytes and (pending_decs or open_gaps):
            if pending_decs:
                pending_decs.pop()
            elif open_gaps:
                open_gaps.pop()
            truncated = True
        events_budget = max(0, max_bytes - _base_size())

        delta_dicts: list[dict[str, object]] = []
        used_bytes = 0
        for ev in events[:max_events]:
            item: dict[str, object] = {
                "commit_position": ev.commit_position,
                "stream_id": ev.stream_id,
                "event_kind": ev.event_kind.value,
                "actor_ref": ev.actor_ref,
                "payload": _redact(thaw_value(ev.payload)),
            }
            size = len(json.dumps(item, default=str).encode("utf-8"))
            if used_bytes + size > events_budget:
                truncated = True
                break
            used_bytes += size
            delta_dicts.append(item)
        if not delta_dicts and events:
            truncated = True

        verified = sum(1 for t in tasks if str(t.get("state")) == "verified")
        return {
            "report_id": report_id,
            "report_state": str(rep.get("state", "unknown")),
            "projection_watermark": self._event_store.get_projection_watermark(),
            "total_tasks": len(tasks),
            "verified_tasks": verified,
            "coverage_ratio": (verified / len(tasks)) if tasks else 1.0,
            "open_gaps": open_gaps,
            "pending_decisions": pending_decs,
            "total_open_gaps": len([g for g in gaps if str(g.get("status")) == "open"]),
            "total_pending_decisions": len(
                [d for d in decisions if str(d.get("status")) == "pending"]
            ),
            "tasks": tasks,
            "changes_since_events": delta_dicts,
            "truncated": truncated,
            "next_changes_since_position": (
                int(str(delta_dicts[-1]["commit_position"]))
                if delta_dicts
                else changes_since_position
            ),
        }

    def record_evaluated_gate_verdict(
        self,
        *,
        report_id: str,
        gate: str,
        target_id: str,
        target_revision: int,
        method: str,
        artifact_digest: str,
        actor_ref: str,
        verdict_id: str,
    ) -> ResultEnvelope:
        """Authority-controlled issuance path for deterministic PASS verdicts (CRIT-01).

        Callable only in-process by SDK/CLI paths that have actually run the
        named evaluator; asserts SYSTEM_AUTHORITY at the service boundary so
        raw transport callers cannot mint deterministic verdicts by hand.
        The recording actor still needs a live GATE_VERDICT_RECORD grant.
        """
        import uuid

        state = self.replay_canonical_state()
        rep = state.reports.get(report_id)
        if rep is None:
            raise DomainError("NOT_FOUND", f"Unknown report {report_id!r}")
        scope = (
            f"ws/{rep.workspace_id}/sem/{rep.semester_id}/"
            f"course/{rep.course_instance_id}/report/{rep.report_id}"
        )
        return self.submit_command(
            CommandRequest(
                command_id=f"gate_issue_{uuid.uuid4().hex[:12]}",
                correlation_id=f"gate_issue_{report_id}",
                scope_ref=scope,
                expected_revisions={
                    f"gate:{report_id}": state.stream_revisions.get(f"gate:{report_id}", 0)
                },
                command_kind=CommandKind.RECORD_GATE_VERDICT,
                payload={
                    "verdict_id": verdict_id,
                    "report_id": report_id,
                    "gate": gate,
                    "target_id": target_id,
                    "target_revision": target_revision,
                    "method": method,
                    "verifier_type": "deterministic",
                    "artifact_digest": artifact_digest,
                    "result": "pass",
                    "diagnostics": [],
                },
            ),
            authenticated_actor_ref=actor_ref,
            authenticated_actor_role=ActorRole.SYSTEM_AUTHORITY,
        )
