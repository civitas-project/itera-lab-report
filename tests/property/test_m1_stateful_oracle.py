"""M1 Hypothesis property & stateful oracle tests for replay, DAG, and persistence."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule

from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultStatus
from itera_lab_report.domain import (
    AcademicPolicyStatus,
    CommandKind,
    GapSeverity,
    InvalidationDimension,
    RiskTier,
    TaskState,
)
from itera_lab_report.infrastructure.clock import UuidIdGenerator

if TYPE_CHECKING:
    from itera_lab_report.ports.clock import ClockPort


class _FixedClock:
    def __init__(self) -> None:
        self.tick = 0

    def now_utc_iso(self) -> str:
        self.tick += 1
        return f"2026-12-02T02:00:{self.tick % 60:02d}+00:00"


class _IndependentReferenceModel:
    """Simple minimal reference oracle independent of production reducers/SQLite."""

    def __init__(self) -> None:
        self.task_ids: set[str] = set()
        self.edges: set[tuple[str, str]] = set()
        self.open_gaps: dict[str, set[str]] = {}
        self.task_states: dict[str, str] = {}
        self.report_rev: int = 0

    def has_path(self, src: str, dst: str) -> bool:
        seen: set[str] = set()
        stack = [src]
        while stack:
            cur = stack.pop()
            if cur == dst:
                return True
            if cur in seen:
                continue
            seen.add(cur)
            for u, v in self.edges:
                if u == cur:
                    stack.append(v)
        return False


class _WorkflowStateMachine(RuleBasedStateMachine):
    """Stateful model-based test driving real SQLiteEventStore against reference oracle."""

    def __init__(self) -> None:
        super().__init__()
        self._tmpdir = tempfile.TemporaryDirectory()
        root = Path(self._tmpdir.name)
        db_path = root / "authority.db"
        self.store = SQLiteEventStore(db_path, wal_mode=False)
        self.cas = CasProtectedStore(root / "cas", db_path)
        self.store.attach_cas_store(self.cas)
        clock: ClockPort = _FixedClock()
        self.svc = AuthorityService(self.store, self.cas, clock, UuidIdGenerator())
        self.oracle = _IndependentReferenceModel()
        self._cmd_seq = 0
        self._task_seq = 0
        self._gap_seq = 0

    def teardown(self) -> None:
        self._tmpdir.cleanup()

    def _next_cmd_id(self) -> str:
        self._cmd_seq += 1
        return f"cmd_{self._cmd_seq}"

    @initialize()
    def init_report(self) -> None:
        cmds: list[tuple[CommandKind, str, dict[str, int], dict[str, Any]]] = [
            (
                CommandKind.CREATE_WORKSPACE,
                "ws/ws1",
                {},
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
                {},
                {"workspace_id": "ws1", "semester_id": "sem1", "label": "2026-1"},
            ),
            (
                CommandKind.CREATE_COURSE_INSTANCE,
                "ws/ws1/sem/sem1",
                {},
                {
                    "semester_id": "sem1",
                    "course_instance_id": "c1",
                    "course_key": "database",
                    "plugin_pin": "db@1.0.0",
                    "academic_policy": AcademicPolicyStatus.ALLOWED.value,
                },
            ),
            (
                CommandKind.CREATE_REPORT,
                "ws/ws1/sem/sem1/course/c1",
                {},
                {
                    "course_instance_id": "c1",
                    "report_id": "r1",
                    "module_id": "m1",
                    "template_version": "b5@1.0.0",
                },
            ),
        ]
        for kind, scope, revs, payload in cmds:
            res = self.svc.submit_command(
                CommandRequest(
                    command_id=self._next_cmd_id(),
                    correlation_id="corr_prop",
                    scope_ref=scope,
                    expected_revisions=revs,
                    command_kind=kind,
                    payload=payload,
                ),
                authenticated_actor_ref="human_1",
            )
            assert res.status == ResultStatus.ACCEPTED
        self.oracle.report_rev = 1

    @rule()
    def add_task(self) -> None:
        self._task_seq += 1
        tid = f"t_{self._task_seq}"
        res = self.svc.submit_command(
            CommandRequest(
                command_id=self._next_cmd_id(),
                correlation_id="corr_prop",
                scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
                expected_revisions={"report:r1": self.oracle.report_rev},
                command_kind=CommandKind.ADD_TASK,
                payload={
                    "report_id": "r1",
                    "task_id": tid,
                    "kind": "step",
                    "risk": RiskTier.LOW.value,
                    "dimensions": [InvalidationDimension.SEMANTIC.value],
                    "input_fingerprint": "fp_1",
                },
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED
        self.oracle.task_ids.add(tid)
        self.oracle.task_states[tid] = TaskState.PENDING.value
        self.oracle.report_rev += 1

    @rule(idx1=st.integers(min_value=1, max_value=12), idx2=st.integers(min_value=1, max_value=12))
    def add_dependency_or_reject_cycle(self, idx1: int, idx2: int) -> None:
        if not self.oracle.task_ids:
            return
        ordered = sorted(self.oracle.task_ids)
        u = ordered[idx1 % len(ordered)]
        v = ordered[idx2 % len(ordered)]
        would_cycle = (u == v) or self.oracle.has_path(v, u)
        already = (u, v) in self.oracle.edges

        res = self.svc.submit_command(
            CommandRequest(
                command_id=self._next_cmd_id(),
                correlation_id="corr_prop",
                scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
                expected_revisions={"report:r1": self.oracle.report_rev},
                command_kind=CommandKind.ADD_DEPENDENCY,
                payload={
                    "report_id": "r1",
                    "predecessor_id": u,
                    "dependent_id": v,
                    "required": True,
                    "dimensions": [InvalidationDimension.SEMANTIC.value],
                },
            ),
            authenticated_actor_ref="human_1",
        )
        if would_cycle or already:
            assert res.status in (ResultStatus.REJECTED, ResultStatus.CONFLICT)
        else:
            assert res.status == ResultStatus.ACCEPTED
            self.oracle.edges.add((u, v))
            self.oracle.report_rev += 1

    @rule(idx=st.integers(min_value=1, max_value=12))
    def record_hard_gap(self, idx: int) -> None:
        if not self.oracle.task_ids:
            return
        ordered = sorted(self.oracle.task_ids)
        tid = ordered[idx % len(ordered)]
        self._gap_seq += 1
        gid = f"g_{self._gap_seq}"
        res = self.svc.submit_command(
            CommandRequest(
                command_id=self._next_cmd_id(),
                correlation_id="corr_prop",
                scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
                expected_revisions={"report:r1": self.oracle.report_rev},
                command_kind=CommandKind.RECORD_GAP,
                payload={
                    "report_id": "r1",
                    "gap_id": gid,
                    "severity": GapSeverity.HARD_BLOCKER.value,
                    "reason": "missing evidence",
                    "impacted_task_ids": [tid],
                    "waivable": False,
                },
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED
        self.oracle.open_gaps[gid] = {tid}
        self.oracle.report_rev += 1

    @rule()
    def resolve_an_open_gap(self) -> None:
        if not self.oracle.open_gaps:
            return
        gid = sorted(self.oracle.open_gaps)[0]
        res = self.svc.submit_command(
            CommandRequest(
                command_id=self._next_cmd_id(),
                correlation_id="corr_prop",
                scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
                expected_revisions={"report:r1": self.oracle.report_rev},
                command_kind=CommandKind.RESOLVE_GAP,
                payload={"gap_id": gid},
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED
        del self.oracle.open_gaps[gid]
        self.oracle.report_rev += 1

    @rule(idx=st.integers(min_value=1, max_value=12))
    def invalidate_from_node(self, idx: int) -> None:
        if not self.oracle.task_ids:
            return
        ordered = sorted(self.oracle.task_ids)
        tid = ordered[idx % len(ordered)]
        res = self.svc.submit_command(
            CommandRequest(
                command_id=self._next_cmd_id(),
                correlation_id="corr_prop",
                scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
                expected_revisions={"report:r1": self.oracle.report_rev},
                command_kind=CommandKind.TRIGGER_INVALIDATION,
                payload={
                    "report_id": "r1",
                    "root_task_id": tid,
                    "dimension": InvalidationDimension.SEMANTIC.value,
                    "new_fingerprint": f"fp_{self._cmd_seq}",
                },
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED
        self.oracle.report_rev += 1

    @rule()
    def stale_revision_write_rejected(self) -> None:
        res = self.svc.submit_command(
            CommandRequest(
                command_id=self._next_cmd_id(),
                correlation_id="corr_prop",
                scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
                expected_revisions={"report:r1": max(0, self.oracle.report_rev - 1)},
                command_kind=CommandKind.ADD_TASK,
                payload={
                    "report_id": "r1",
                    "task_id": "stale_t",
                    "kind": "step",
                    "risk": RiskTier.LOW.value,
                    "dimensions": ["semantic"],
                    "input_fingerprint": "fp_x",
                },
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.CONFLICT

    @invariant()
    def check_replay_and_projection_parity(self) -> None:
        replayed = self.store.replay_state()
        assert set(replayed.tasks.keys()) == self.oracle.task_ids
        assert replayed.reports["r1"].revision == self.oracle.report_rev
        assert self.store.verify_projections_match_replay()
        assert self.store.get_projection_watermark() == replayed.last_commit_position


TestWorkflowStateMachine = _WorkflowStateMachine.TestCase
TestWorkflowStateMachine.settings = settings(max_examples=25, stateful_step_count=18, deadline=None)


@pytest.mark.property
@given(
    edges=st.lists(
        st.tuples(st.integers(0, 6), st.integers(0, 6)),
        max_size=20,
    )
)
@settings(max_examples=50, deadline=None)
def test_property_dag_never_admits_cycle_into_canonical_state(
    edges: list[tuple[int, int]],
) -> None:
    """Property: arbitrary edge sequences never produce a cycle in persisted DAG."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db_path = root / "prop.db"
        store = SQLiteEventStore(db_path, wal_mode=False)
        cas = CasProtectedStore(root / "cas", db_path)
        store.attach_cas_store(cas)
        svc = AuthorityService(store, cas, _FixedClock(), UuidIdGenerator())

        for idx, (kind, scope, payload) in enumerate(
            [
                (
                    CommandKind.CREATE_WORKSPACE,
                    "ws/w",
                    {
                        "workspace_id": "w",
                        "owner_actor": "h",
                        "active_profile_id": "p",
                        "grant_expires_at_utc": "2027-12-02T00:00:00+00:00",
                    },
                ),
                (
                    CommandKind.CREATE_SEMESTER,
                    "ws/w",
                    {"workspace_id": "w", "semester_id": "s", "label": "2026"},
                ),
                (
                    CommandKind.CREATE_COURSE_INSTANCE,
                    "ws/w/sem/s",
                    {
                        "semester_id": "s",
                        "course_instance_id": "c",
                        "course_key": "database",
                        "plugin_pin": "db@1",
                        "academic_policy": "allowed",
                    },
                ),
                (
                    CommandKind.CREATE_REPORT,
                    "ws/w/sem/s/course/c",
                    {
                        "course_instance_id": "c",
                        "report_id": "r",
                        "module_id": "m",
                        "template_version": "b5@1",
                    },
                ),
            ]
        ):
            assert (
                svc.submit_command(
                    CommandRequest(
                        command_id=f"init_{idx}",
                        correlation_id="corr",
                        scope_ref=scope,
                        command_kind=kind,
                        payload=payload,
                    ),
                    authenticated_actor_ref="h",
                ).status
                == ResultStatus.ACCEPTED
            )

        rev = 1
        for i in range(7):
            res = svc.submit_command(
                CommandRequest(
                    command_id=f"task_{i}",
                    correlation_id="corr",
                    scope_ref="ws/w/sem/s/course/c/report/r",
                    expected_revisions={"report:r": rev},
                    command_kind=CommandKind.ADD_TASK,
                    payload={
                        "report_id": "r",
                        "task_id": f"n{i}",
                        "kind": "step",
                        "risk": "low",
                        "dimensions": ["semantic"],
                        "input_fingerprint": "fp",
                    },
                ),
                authenticated_actor_ref="h",
            )
            assert res.status == ResultStatus.ACCEPTED
            rev += 1

        for e_idx, (u, v) in enumerate(edges):
            res = svc.submit_command(
                CommandRequest(
                    command_id=f"edge_{e_idx}",
                    correlation_id="corr",
                    scope_ref="ws/w/sem/s/course/c/report/r",
                    expected_revisions={"report:r": rev},
                    command_kind=CommandKind.ADD_DEPENDENCY,
                    payload={
                        "report_id": "r",
                        "predecessor_id": f"n{u}",
                        "dependent_id": f"n{v}",
                        "required": True,
                        "dimensions": ["semantic"],
                    },
                ),
                authenticated_actor_ref="h",
            )
            if res.status == ResultStatus.ACCEPTED:
                rev += 1

        final_state = store.replay_state()
        # Independent cycle check via topological Kahn algorithm
        indeg: dict[str, int] = dict.fromkeys(final_state.tasks, 0)
        adj: dict[str, list[str]] = {tid: [] for tid in final_state.tasks}
        for edge in final_state.edges:
            adj[edge.predecessor_id].append(edge.dependent_id)
            indeg[edge.dependent_id] += 1
        q = [tid for tid, deg in indeg.items() if deg == 0]
        visited = 0
        while q:
            cur = q.pop()
            visited += 1
            for nxt in adj[cur]:
                indeg[nxt] -= 1
                if indeg[nxt] == 0:
                    q.append(nxt)
        assert visited == len(final_state.tasks)
