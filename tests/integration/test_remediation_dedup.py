"""Remediation regression tests for temp.md §6.2 (secure idempotency, A4)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultStatus
from itera_lab_report.domain import AcademicPolicyStatus, CommandKind
from itera_lab_report.infrastructure.clock import UuidIdGenerator

if TYPE_CHECKING:
    from pathlib import Path


class _ManualClock:
    def __init__(self, current: str = "2026-12-02T03:00:00+00:00") -> None:
        self.current = current

    def now_utc_iso(self) -> str:
        return self.current


def _make_service(
    tmp_path: Path,
) -> tuple[AuthorityService, SQLiteEventStore, CasProtectedStore, _ManualClock]:
    db_path = tmp_path / "authority.db"
    store = SQLiteEventStore(db_path, wal_mode=True)
    cas = CasProtectedStore(tmp_path / "cas", db_path)
    store.attach_cas_store(cas)
    clock = _ManualClock()
    svc = AuthorityService(store, cas, clock, UuidIdGenerator())
    return svc, store, cas, clock


def _bootstrap_report(svc: AuthorityService) -> None:
    setup = [
        (
            CommandKind.CREATE_WORKSPACE,
            "ws/ws1",
            {
                "workspace_id": "ws1",
                "owner_actor": "human_1",
                "active_profile_id": "linux-x86_64",
                "grant_expires_at_utc": "2027-12-02T00:00:00+00:00",
                "owner_grant_id": "grant_owner",
            },
        ),
        (
            CommandKind.CREATE_SEMESTER,
            "ws/ws1",
            {"workspace_id": "ws1", "semester_id": "sem1", "label": "2026-1"},
        ),
        (
            CommandKind.CREATE_COURSE_INSTANCE,
            "ws/ws1/sem/sem1",
            {
                "semester_id": "sem1",
                "course_instance_id": "c1",
                "course_key": "computer-networks",
                "plugin_pin": "cn@1.0.0",
                "academic_policy": AcademicPolicyStatus.ALLOWED.value,
            },
        ),
        (
            CommandKind.CREATE_REPORT,
            "ws/ws1/sem/sem1/course/c1",
            {
                "course_instance_id": "c1",
                "report_id": "r1",
                "module_id": "mod5",
                "template_version": "b5@1.0.0",
            },
        ),
    ]
    for i, (kind, scope, payload) in enumerate(setup):
        res = svc.submit_command(
            CommandRequest(
                command_id=f"boot_{i}",
                correlation_id="corr_boot",
                scope_ref=scope,
                command_kind=kind,
                payload=payload,
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED


def _add_task_request() -> CommandRequest:
    return CommandRequest(
        command_id="cmd_dedup_secure",
        correlation_id="corr_dedup_secure",
        scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
        expected_revisions={"report:r1": 1},
        command_kind=CommandKind.ADD_TASK,
        payload={
            "report_id": "r1",
            "task_id": "t_dedup",
            "kind": "step",
            "risk": "low",
            "dimensions": ["semantic"],
            "input_fingerprint": "fp1",
        },
    )


@pytest.mark.integration
def test_dedup_bound_to_actor_and_rechecks_grant_liveness(tmp_path: Path) -> None:
    svc, store, _cas, _clock = _make_service(tmp_path)
    _bootstrap_report(svc)

    req = _add_task_request()
    first = svc.submit_command(req, authenticated_actor_ref="human_1")
    assert first.status == ResultStatus.ACCEPTED
    events_after_first = len(store.list_events())

    # Legitimate retry by the same actor: cached result, no new side effects.
    retry = svc.submit_command(req, authenticated_actor_ref="human_1")
    assert retry.status == ResultStatus.ACCEPTED
    assert len(store.list_events()) == events_after_first

    # A different actor replaying the identical scope/command/payload must not
    # receive the cached ACCEPTED envelope.
    foreign = svc.submit_command(req, authenticated_actor_ref="agent_2")
    assert foreign.status != ResultStatus.ACCEPTED
    assert len(store.list_events()) == events_after_first

    # After the actor's grants are revoked, even the original actor cannot
    # replay through the dedup cache.
    revoke = svc.submit_command(
        CommandRequest(
            command_id="cmd_revoke_owner",
            correlation_id="corr_revoke",
            scope_ref="ws/ws1",
            command_kind=CommandKind.REVOKE_GRANT,
            payload={"workspace_id": "ws1", "grant_id": "grant_owner"},
        ),
        authenticated_actor_ref="human_1",
    )
    assert revoke.status == ResultStatus.ACCEPTED, revoke.diagnostics

    after_revoke = svc.submit_command(req, authenticated_actor_ref="human_1")
    assert after_revoke.status != ResultStatus.ACCEPTED


@pytest.mark.integration
def test_dedup_table_migration_preserves_rows_on_reopen(tmp_path: Path) -> None:
    svc, _store, _cas, _clock = _make_service(tmp_path)
    _bootstrap_report(svc)
    req = _add_task_request()
    assert svc.submit_command(req, authenticated_actor_ref="human_1").status == (
        ResultStatus.ACCEPTED
    )

    # Reopen the same database file: schema init must migrate in place and keep
    # dedup working for the original actor.
    db_path = tmp_path / "authority.db"
    cas2 = CasProtectedStore(tmp_path / "cas", db_path)
    store2 = SQLiteEventStore(db_path, cas_store=cas2)
    svc2 = AuthorityService(store2, cas2, _clock, UuidIdGenerator())
    replay = svc2.submit_command(req, authenticated_actor_ref="human_1")
    assert replay.status == ResultStatus.ACCEPTED
    assert svc2.get_report_tasks("r1")
