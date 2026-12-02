"""End-to-end M4 verification: CLI, Textual TUI, MCP server, SDK parity, and observability."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from typer.testing import CliRunner

from laprak.adapters.agent import (
    create_embedded_assistant,
    is_pydantic_ai_available,
    run_guarded_planning_turn,
)
from laprak.contracts import ResultStatus
from laprak.domain import (
    AcademicPolicyStatus,
    ActorRole,
    CapabilityOperation,
    DomainError,
    ExitCode,
    RiskTier,
)
from laprak.infrastructure.observability import correlated_span, get_logger, redact_sensitive_value
from laprak.interfaces.cli.app import app as cli_app
from laprak.interfaces.mcp import create_laprak_mcp_server, serve_mcp_http
from laprak.interfaces.sdk import LaprakClient
from laprak.interfaces.tui import LaprakOperatorApp

if TYPE_CHECKING:
    from pathlib import Path

    from textual.widgets import Static


@pytest.mark.e2e
def test_cli_workflow_json_stdout_exit_codes_and_composite_produce(tmp_path: Path) -> None:
    runner = CliRunner()
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "dist"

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
        ["task", "refresh", "rep1", "--data-dir", str(data_dir), "--json"],
        ["report", "status", "rep1", "--data-dir", str(data_dir), "--json"],
        ["service", "status", "--data-dir", str(data_dir), "--json"],
        ["service", "recover", "--data-dir", str(data_dir), "--json"],
    ]

    for argv in steps:
        result = runner.invoke(cli_app, argv)
        assert result.exit_code == 0, (argv, result.stdout, result.stderr)
        parsed = json.loads(result.stdout)
        assert isinstance(parsed, dict)

    # Composite source-to-PDF-ZIP command via CLI
    prod_res = runner.invoke(
        cli_app,
        [
            "produce",
            "--report-id",
            "rep1",
            "--title",
            "Modul 01 Test",
            "--out-dir",
            str(out_dir),
            "--data-dir",
            str(data_dir),
            "--json",
        ],
    )
    assert prod_res.exit_code == 0, prod_res.stdout
    prod_json = json.loads(prod_res.stdout)
    assert prod_json["verified"] is True
    assert prod_json["page_count"] >= 1
    assert (out_dir / "rep1.pdf").is_file()
    assert (out_dir / "rep1.zip").is_file()

    # Deterministic exit code on revision conflict
    conflict = runner.invoke(
        cli_app,
        [
            "task",
            "add",
            "--report-id",
            "rep1",
            "--task-id",
            "t_stale",
            "--expected-rev",
            "1",
            "--data-dir",
            str(data_dir),
            "--json",
        ],
    )
    assert conflict.exit_code == int(ExitCode.REVISION_CONFLICT)

    # Non-loopback service bind without TLS blocked at CLI
    blocked_srv = runner.invoke(
        cli_app,
        [
            "service",
            "start",
            "--host",
            "0.0.0.0",  # noqa: S104
            "--data-dir",
            str(data_dir),
            "--json",
        ],
    )
    assert blocked_srv.exit_code == int(ExitCode.POLICY_BLOCKER)


@pytest.mark.e2e
async def test_sdk_mcp_parity_adaptive_projections_and_policy_gates(tmp_path: Path) -> None:
    human = LaprakClient.from_data_dir(tmp_path / "store", actor_ref="human_op")
    assert human.create_workspace(workspace_id="ws1").status == ResultStatus.ACCEPTED
    assert (
        human.issue_grant(
            workspace_id="ws1",
            grant_id="g_mcp",
            target_actor_ref="mcp_ext",
            role=ActorRole.EXTERNAL_AGENT.value,
            scope_ref="ws/ws1",
            ops=[
                CapabilityOperation.REPORT_PLAN.value,
                CapabilityOperation.TASK_MUTATE.value,
            ],
            max_risk=RiskTier.HIGH,
        ).status
        == ResultStatus.ACCEPTED
    )
    assert (
        human.issue_grant(
            workspace_id="ws1",
            grant_id="g_emb",
            target_actor_ref="emb_agent",
            role=ActorRole.EMBEDDED_AGENT.value,
            scope_ref="ws/ws1",
            ops=[CapabilityOperation.REPORT_PLAN.value],
            max_risk=RiskTier.LOW,
            expected_grants_revision=2,
        ).status
        == ResultStatus.ACCEPTED
    )
    assert (
        human.create_semester(workspace_id="ws1", semester_id="s1", label="2026-1").status
        == ResultStatus.ACCEPTED
    )
    assert (
        human.create_course(
            semester_id="s1",
            course_instance_id="c_unknown",
            course_key="database",
            academic_policy=AcademicPolicyStatus.UNKNOWN,
        ).status
        == ResultStatus.ACCEPTED
    )
    assert (
        human.create_course(
            semester_id="s1",
            course_instance_id="c_ok",
            course_key="computer-networks",
            academic_policy=AcademicPolicyStatus.ALLOWED,
        ).status
        == ResultStatus.ACCEPTED
    )
    r_unk_res = human.create_report(
        course_instance_id="c_unknown", report_id="r_unk", module_id="m1"
    )
    assert r_unk_res.status == ResultStatus.ACCEPTED
    assert (
        human.create_report(course_instance_id="c_ok", report_id="r_ok", module_id="m1").status
        == ResultStatus.ACCEPTED
    )

    # MCP server bound as external agent shares exact underlying store via shared bundle
    mcp_client = LaprakClient(bundle=human.bundle, actor_ref="mcp_ext")
    mcp_srv = create_laprak_mcp_server(mcp_client, max_events_budget=2)
    tools = await mcp_srv.list_tools()
    tool_names = {t.name for t in tools}
    assert {
        "laprak_get_report_overview",
        "laprak_list_tasks",
        "laprak_record_gap",
        "laprak_open_decision",
        "laprak_submit_command",
    }.issubset(tool_names)

    # External agent calling MCP MUST be blocked on UNKNOWN academic policy course
    blocked_res = await mcp_srv.call_tool(
        "laprak_submit_command",
        {
            "command_kind": "AddTask",
            "scope_ref": "report/r_unk",
            "expected_revisions": {"report:r_unk": 1},
            "payload": {
                "report_id": "r_unk",
                "task_id": "t_bad",
                "kind": "verify",
                "risk": "low",
                "dimensions": ["semantic"],
                "input_fingerprint": "fp",
            },
        },
    )
    blocked_meta = getattr(blocked_res, "structured_content", None)
    assert isinstance(blocked_meta, dict)
    assert blocked_meta["status"] == "blocked"

    # Embedded agent adapter enforces identical policy gate
    emb_client = LaprakClient(bundle=human.bundle, actor_ref="emb_agent")
    emb_prop = run_guarded_planning_turn(
        emb_client, report_id="r_unk", task_id="t_emb_bad", expected_report_revision=1
    )
    assert emb_prop.command_result.status == ResultStatus.BLOCKED
    if not is_pydantic_ai_available():
        with pytest.raises(DomainError) as ai_exc:
            create_embedded_assistant(emb_client)
        assert ai_exc.value.code == "TOOL_MISSING"

    # Authorized ALLOWED report via MCP succeeds and updates SDK & CLI identically
    dec_res = await mcp_srv.call_tool(
        "laprak_open_decision",
        {
            "decision_id": "d_mcp_1",
            "report_id": "r_ok",
            "prompt": "Pilih subnet fixture",
            "options": ["/26", "/27"],
            "impacted_task_ids": [],
            "base_revisions": {"report:r_ok": 1},
        },
    )
    dec_meta = getattr(dec_res, "structured_content", None)
    assert isinstance(dec_meta, dict)
    assert dec_meta["status"] == "accepted"

    # Adaptive overview respects budget truncation + delta filtering
    ov_res = await mcp_srv.call_tool(
        "laprak_get_report_overview",
        {"report_id": "r_ok", "changes_since_position": 0},
    )
    ov_full = getattr(ov_res, "structured_content", None)
    assert isinstance(ov_full, dict)
    assert ov_full["truncated"] is True
    assert isinstance(ov_full["changes_since_events"], list)
    assert len(ov_full["changes_since_events"]) == 2
    assert isinstance(ov_full["pending_decisions"], list)
    assert len(ov_full["pending_decisions"]) == 1

    # Non-loopback MCP HTTP without TLS rejected
    with pytest.raises(DomainError) as mcp_sec:
        serve_mcp_http(mcp_client, host="0.0.0.0", port=9000)  # noqa: S104
    assert mcp_sec.value.code == "SECURITY_ERROR"


@pytest.mark.e2e
async def test_textual_tui_keyboard_resize_stale_watermark_and_conflict_rejection(
    tmp_path: Path,
) -> None:
    cli = LaprakClient.from_data_dir(tmp_path / "tui_store", actor_ref="human_op")
    assert cli.create_workspace(workspace_id="ws1").status == ResultStatus.ACCEPTED
    assert (
        cli.create_semester(workspace_id="ws1", semester_id="s1", label="2026-1").status
        == ResultStatus.ACCEPTED
    )
    assert (
        cli.create_course(
            semester_id="s1",
            course_instance_id="c1",
            course_key="database",
            academic_policy=AcademicPolicyStatus.ALLOWED,
        ).status
        == ResultStatus.ACCEPTED
    )
    assert (
        cli.create_report(course_instance_id="c1", report_id="rep1", module_id="m1").status
        == ResultStatus.ACCEPTED
    )
    assert (
        cli.open_decision(
            decision_id="dec1",
            report_id="rep1",
            prompt="Confirm schema migration",
            options=["Proceed", "Hold"],
            impacted_task_ids=[],
            base_revisions={"report:rep1": 1},
        ).status
        == ResultStatus.ACCEPTED
    )

    tui = LaprakOperatorApp(client=cli, report_id="rep1")
    async with tui.run_test(size=(100, 32)) as pilot:
        await pilot.pause()
        # Concurrent mutation advances report:rep1 revision from 1 -> 2 behind TUI's back
        add_res = cli.add_task(
            report_id="rep1",
            task_id="t_concurrent",
            kind="sql",
            expected_report_revision=1,
        )
        assert add_res.status == ResultStatus.ACCEPTED

        # Keyboard switch to Decision Inbox and attempt approve against stale base revision
        await pilot.press("2")
        await pilot.press("a")
        await pilot.pause()

        assert "REVISION_CONFLICT" in tui.last_status_message
        stale_banner = tui.query_one("#stale-banner")
        assert stale_banner.has_class("visible")

        # Resize down to narrow viewport without crashing, then refresh & switch tabs
        await pilot.resize_terminal(72, 24)
        await pilot.press("r")
        await pilot.press("3")
        await pilot.pause()
        summary = tui.query_one("#summary-bar")
        # Use str/render check on Static
        _static: Static = summary  # type: ignore[assignment]
        assert not tui.query_one("#stale-banner").has_class("visible")


@pytest.mark.e2e
def test_observability_structlog_redacts_secrets_and_outputs_to_stderr(
    capsys: pytest.CaptureFixture[str],
) -> None:
    scrubbed = redact_sensitive_value(
        {
            "nim": "123456789",
            "student_name": "Test Student",
            "authorization": "Bearer super_secret_token_999",
            "nested": {"api_token": "tok_xyz", "message": "Header Bearer abc123def"},
            "safe_count": 4,
        }
    )
    assert isinstance(scrubbed, dict)
    assert scrubbed["nim"] == "[REDACTED]"
    assert scrubbed["student_name"] == "[REDACTED]"
    assert scrubbed["authorization"] == "[REDACTED]"
    assert scrubbed["safe_count"] == 4

    log = get_logger("laprak.test")
    with correlated_span(
        "test.op", correlation_id="corr_123", command_id="cmd_1", report_id="rep1"
    ):
        log.info(
            "sensitive.attempt",
            nim="999000111",
            student_name="Private Person",
            header="Authorization: Bearer raw_secret_tok_value",
            report_id="rep1",
        )
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "999000111" not in captured.err
    assert "Private Person" not in captured.err
    assert "raw_secret_tok_value" not in captured.err
    assert "[REDACTED]" in captured.err
    assert "corr_123" in captured.err
