"""Remediation regression tests for temp.md §6.1/§6.3/§6.4 + §9 (transport authorization)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx
import pytest
from typer.testing import CliRunner

from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.adapters.transport import CredentialRegistry
from itera_lab_report.adapters.transport.server import run_authority_server
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultStatus
from itera_lab_report.domain import (
    AcademicPolicyStatus,
    ActorRole,
    CommandKind,
    DomainError,
    RiskTier,
)
from itera_lab_report.domain.values import InvalidationDimension
from itera_lab_report.infrastructure.clock import ManualClock, UuidIdGenerator
from itera_lab_report.interfaces.cli.app import app as cli_app
from itera_lab_report.interfaces.sdk import IteraLabReportClient
from itera_lab_report.services.authority import AuthorityRuntime

if TYPE_CHECKING:
    from pathlib import Path

REPORT_SCOPE = "ws/ws1/sem/sem1/course/crs1/report/rep1"


def _seed_runtime(tmp_path: Path):
    db_path = tmp_path / "authority" / "events.sqlite3"
    cas = CasProtectedStore(tmp_path / "authority" / "cas", db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    clock = ManualClock()
    id_gen = UuidIdGenerator()
    svc = AuthorityService(store, cas, clock, id_gen)
    creds = CredentialRegistry()
    human_tok = creds.issue_ephemeral_token(actor_ref="human_1", role=ActorRole.HUMAN_OPERATOR)
    human2_tok = creds.issue_ephemeral_token(actor_ref="human_2", role=ActorRole.HUMAN_OPERATOR)
    worker_tok = creds.issue_ephemeral_token(actor_ref="worker_1", role=ActorRole.WORKER_NODE)
    runtime = AuthorityRuntime(
        service=svc, clock=clock, id_gen=id_gen, credentials=creds, supervisor_actor_ref="human_1"
    )

    def submit(
        cid: str,
        kind: CommandKind,
        scope: str,
        payload: dict[str, object],
        actor: str = "human_1",
        revs: dict[str, int] | None = None,
    ):
        res = runtime.submit_command(
            CommandRequest(
                command_id=cid,
                correlation_id="corr_t",
                scope_ref=scope,
                expected_revisions=revs or {},
                command_kind=kind,
                payload=payload,
            ),
            authenticated_actor_ref=actor,
        )
        assert res.status == ResultStatus.ACCEPTED, res
        return res

    submit(
        "c_ws1",
        CommandKind.CREATE_WORKSPACE,
        "ws/ws1",
        {
            "workspace_id": "ws1",
            "owner_actor": "human_1",
            "active_profile_id": "linux-x86_64",
            "grant_expires_at_utc": "2028-01-01T00:00:00+00:00",
            "owner_grant_id": "grant_h1",
        },
    )
    submit(
        "c_ws2",
        CommandKind.CREATE_WORKSPACE,
        "ws/ws2",
        {
            "workspace_id": "ws2",
            "owner_actor": "human_2",
            "active_profile_id": "linux-x86_64",
            "grant_expires_at_utc": "2028-01-01T00:00:00+00:00",
            "owner_grant_id": "grant_h2",
        },
        actor="human_2",
    )
    submit(
        "c_sem",
        CommandKind.CREATE_SEMESTER,
        "ws/ws1",
        {"workspace_id": "ws1", "semester_id": "sem1", "label": "2026-1"},
    )
    submit(
        "c_course",
        CommandKind.CREATE_COURSE_INSTANCE,
        "ws/ws1/sem/sem1",
        {
            "semester_id": "sem1",
            "course_instance_id": "crs1",
            "course_key": "computer-networks",
            "plugin_pin": "cn@1.0.0",
            "academic_policy": AcademicPolicyStatus.ALLOWED.value,
        },
    )
    submit(
        "c_rep",
        CommandKind.CREATE_REPORT,
        "ws/ws1/sem/sem1/course/crs1",
        {
            "course_instance_id": "crs1",
            "report_id": "rep1",
            "module_id": "mod1",
            "template_version": "1.0.0",
        },
    )
    submit(
        "c_grant_w",
        CommandKind.ISSUE_GRANT,
        REPORT_SCOPE,
        {
            "workspace_id": "ws1",
            "scope_ref": REPORT_SCOPE,
            "grant_id": "grant_worker",
            "target_actor_ref": "worker_1",
            "role": "worker_node",
            "ops": ["task_execute"],
            "max_risk": "low",
            "expires_at_utc": "2028-01-01T00:00:00+00:00",
        },
    )
    rep_rev = int(runtime.query_report("rep1")["revision"])  # type: ignore[index-arg-type]
    submit(
        "c_task",
        CommandKind.ADD_TASK,
        REPORT_SCOPE,
        {
            "report_id": "rep1",
            "task_id": "t1",
            "kind": "verify",
            "risk": RiskTier.LOW.value,
            "dimensions": [InvalidationDimension.SEMANTIC.value],
            "input_fingerprint": "fp1",
        },
        revs={"report:rep1": rep_rev},
    )
    return runtime, human_tok, human2_tok, worker_tok


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.conformance
def test_a1_report_queries_require_scoped_read_grant(tmp_path: Path) -> None:
    runtime, human_tok, _h2, worker_tok = _seed_runtime(tmp_path)
    with run_authority_server(runtime, host="127.0.0.1", port=0) as srv:
        base = srv.base_url
        # Owner human: allowed.
        ok = httpx.get(f"{base}/v1/reports/rep1/tasks", headers=_hdr(human_tok), timeout=10.0)
        assert ok.status_code == 200, ok.text
        # Worker token (task_execute only, no report_read): forbidden.
        denied = httpx.get(f"{base}/v1/reports/rep1/tasks", headers=_hdr(worker_tok), timeout=10.0)
        assert denied.status_code == 403, denied.text
        denied_report = httpx.get(f"{base}/v1/reports/rep1", headers=_hdr(worker_tok), timeout=10.0)
        assert denied_report.status_code == 403, denied_report.text


@pytest.mark.conformance
def test_a3_blob_read_requires_grant_on_referencing_workspace(tmp_path: Path) -> None:
    runtime, human_tok, human2_tok, _worker_tok = _seed_runtime(tmp_path)
    staged = runtime.stage_protected_bytes(
        b"scoped-secret", domain="sensitive", content_type="text/plain"
    )
    res = runtime.submit_command(
        CommandRequest(
            command_id="c_ev",
            correlation_id="c",
            scope_ref=REPORT_SCOPE,
            command_kind=CommandKind.ATTACH_EVIDENCE,
            payload={
                "report_id": "rep1",
                "task_id": "t1",
                "evidence_id": "ev1",
                "evidence_kind": "screenshot",
                "capture_origin": "operator",
                "protected_ref": {
                    "ref_id": staged.protected_ref.ref_id,
                    "domain": "sensitive",
                },
                "verified": True,
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert res.status == ResultStatus.ACCEPTED, res

    ref_path = f"/v1/blobs/sensitive/{staged.protected_ref.ref_id}"
    with run_authority_server(runtime, host="127.0.0.1", port=0) as srv:
        ok = httpx.get(f"{srv.base_url}{ref_path}", headers=_hdr(human_tok), timeout=10.0)
        assert ok.status_code == 200, ok.text
        # human_2 owns ws2 only: any-grant-is-enough must fail here.
        denied = httpx.get(f"{srv.base_url}{ref_path}", headers=_hdr(human2_tok), timeout=10.0)
        assert denied.status_code == 403, denied.text


@pytest.mark.conformance
def test_a2_blob_staging_requires_scope_grant(tmp_path: Path) -> None:
    runtime, human_tok, human2_tok, _worker_tok = _seed_runtime(tmp_path)
    with run_authority_server(runtime, host="127.0.0.1", port=0) as srv:
        stage_url = f"{srv.base_url}/v1/blobs/stage"
        ok = httpx.post(
            stage_url,
            params={"domain": "workspace", "content_type": "text/plain", "scope_ref": REPORT_SCOPE},
            content=b"hello-scope",
            headers=_hdr(human_tok),
            timeout=10.0,
        )
        assert ok.status_code == 200, ok.text
        # human_2 has no grant on ws1 report scope.
        denied = httpx.post(
            stage_url,
            params={"domain": "workspace", "content_type": "text/plain", "scope_ref": REPORT_SCOPE},
            content=b"hello-scope",
            headers=_hdr(human2_tok),
            timeout=10.0,
        )
        assert denied.status_code == 403, denied.text
        # Missing scope_ref is refused, not silently allowed.
        missing = httpx.post(
            stage_url,
            params={"domain": "workspace", "content_type": "text/plain"},
            content=b"hello-scope",
            headers=_hdr(human_tok),
            timeout=10.0,
        )
        assert missing.status_code in (403, 422), missing.text


@pytest.mark.conformance
def test_a10_bounded_body_helper_rejects_oversized_stream() -> None:
    from itera_lab_report.adapters.transport.authority_http import read_bounded_body

    class _FakeRequest:
        async def stream(self):  # type: ignore[no-untyped-def]
            yield b"x" * 600
            yield b"y" * 600

    import asyncio

    with pytest.raises(DomainError) as exc:
        asyncio.run(read_bounded_body(_FakeRequest(), limit=1000))  # type: ignore[arg-type]
    assert exc.value.code == "PAYLOAD_TOO_LARGE"


@pytest.mark.e2e
def test_overview_is_report_scoped_with_continuation_cursor(tmp_path: Path) -> None:
    runner = CliRunner()
    data_dir = tmp_path / "data"
    steps = [
        ["init", "--workspace-id", "ws1", "--data-dir", str(data_dir), "--json"],
        [
            "workspace",
            "semester-add",
            "--workspace-id",
            "ws1",
            "--semester-id",
            "sem1",
            "--label",
            "2026-1",
            "--data-dir",
            str(data_dir),
            "--json",
        ],
        [
            "workspace",
            "course-add",
            "--semester-id",
            "sem1",
            "--course-id",
            "c_cn",
            "--course-key",
            "computer-networks",
            "--data-dir",
            str(data_dir),
            "--json",
        ],
        [
            "report",
            "create",
            "--course-id",
            "c_cn",
            "--report-id",
            "rep1",
            "--module-id",
            "mod1",
            "--data-dir",
            str(data_dir),
            "--json",
        ],
        [
            "report",
            "create",
            "--course-id",
            "c_cn",
            "--report-id",
            "rep2",
            "--module-id",
            "mod2",
            "--data-dir",
            str(data_dir),
            "--json",
        ],
        [
            "task",
            "add",
            "--report-id",
            "rep1",
            "--task-id",
            "t1",
            "--kind",
            "verify",
            "--expected-rev",
            "1",
            "--data-dir",
            str(data_dir),
            "--json",
        ],
        [
            "task",
            "add",
            "--report-id",
            "rep2",
            "--task-id",
            "t2",
            "--kind",
            "verify",
            "--expected-rev",
            "1",
            "--data-dir",
            str(data_dir),
            "--json",
        ],
    ]
    for argv in steps:
        result = runner.invoke(cli_app, argv)
        assert result.exit_code == 0, (argv, result.stdout, result.stderr)

    client = IteraLabReportClient.from_data_dir(data_dir, actor_ref="human_operator")
    first = client.get_report_overview("rep1", changes_since_position=0, max_events=1)
    assert first.truncated is True
    assert first.next_changes_since_position > 0
    for ev in first.changes_since_events:
        raw_payload = ev.get("payload")
        payload_report = raw_payload.get("report_id") if isinstance(raw_payload, dict) else None
        assert ev["stream_id"] == "report:rep1" or payload_report == "rep1", ev

    second = client.get_report_overview(
        "rep1", changes_since_position=first.next_changes_since_position, max_events=500
    )
    first_positions = {int(str(ev["commit_position"])) for ev in first.changes_since_events}
    second_positions = {int(str(ev["commit_position"])) for ev in second.changes_since_events}
    assert first_positions.isdisjoint(second_positions)
    for ev in second.changes_since_events:
        raw_payload = ev.get("payload")
        payload_report = raw_payload.get("report_id") if isinstance(raw_payload, dict) else None
        assert ev["stream_id"] == "report:rep1" or payload_report == "rep1", ev

    full = client.get_report_overview("rep1", changes_since_position=0, max_events=500)
    assert first_positions | second_positions == {
        int(str(ev["commit_position"])) for ev in full.changes_since_events
    }


@pytest.mark.conformance
def test_mcp_http_passes_host_port_and_auth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import itera_lab_report.interfaces.mcp.server as mcp_mod

    captured: dict[str, object] = {}

    class _FakeServer:
        def __init__(self, *args: object, **kwargs: object) -> None:
            captured["init_kwargs"] = kwargs

        def tool(self, *args: object, **kwargs: object):  # type: ignore[no-untyped-def]
            def _decorator(fn):  # type: ignore[no-untyped-def]
                return fn

            return _decorator

        def run(self, **kwargs: object) -> None:
            captured["run_kwargs"] = kwargs

    monkeypatch.setattr(mcp_mod, "MCPServer", _FakeServer)
    client = object()  # serve path only forwards transport settings
    mcp_mod.serve_mcp_http(client, host="127.0.0.1", port=9876, bearer_token="test-token")  # type: ignore[arg-type]
    assert captured["run_kwargs"] == {  # type: ignore[comparison-overlap]
        "transport": "streamable-http",
        "host": "127.0.0.1",
        "port": 9876,
    }
    init_kwargs = captured["init_kwargs"]  # type: ignore[assignment]
    assert isinstance(init_kwargs, dict)
    assert init_kwargs.get("token_verifier") is not None
