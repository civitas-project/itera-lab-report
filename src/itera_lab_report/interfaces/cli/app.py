"""Root Typer CLI entrypoint routing strictly through application/SDK handlers."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from itera_lab_report.application.system import collect_doctor_report, collect_version_report
from itera_lab_report.contracts import CheckStatus, ResultEnvelope, ResultStatus
from itera_lab_report.contracts.envelopes import map_domain_error_to_exit_code
from itera_lab_report.domain.errors import DomainError, ExitCode
from itera_lab_report.domain.ids import ProtectionDomain
from itera_lab_report.domain.ir import (
    DocumentMetadata,
    ParagraphNode,
    SectionNode,
    SemanticDocument,
    TemplateLayer,
    TextRun,
    compose_template_config,
)
from itera_lab_report.domain.values import AcademicPolicyStatus, RiskTier
from itera_lab_report.infrastructure.bootstrap import (
    backup_authority,
    ensure_bind_security,
    read_runtime_connection_descriptor,
    restore_authority,
    start_authority_http_server,
)
from itera_lab_report.infrastructure.probes import HostSystemProbe
from itera_lab_report.interfaces.mcp import serve_mcp_http, serve_mcp_stdio
from itera_lab_report.interfaces.sdk import IteraLabReportClient
from itera_lab_report.interfaces.tui import IteraLabReportOperatorApp

app = typer.Typer(
    name="itera-lab-report",
    help="ITERA Lab Report: Private agentic lab report production system (ITERA Informatics).",
    no_args_is_help=True,
    add_completion=False,
)

service_app = typer.Typer(
    help="Single-authority daemon & recovery operations.",
    no_args_is_help=True,
)
workspace_app = typer.Typer(
    help="Workspace, semester, course, and grant management.",
    no_args_is_help=True,
)
report_app = typer.Typer(
    help="Report lifecycle, composite build, and query operations.",
    no_args_is_help=True,
)
task_app = typer.Typer(help="Task DAG planning and readiness commands.", no_args_is_help=True)
decision_app = typer.Typer(help="Governed Decision Inbox commands.", no_args_is_help=True)
gap_app = typer.Typer(help="Academic, evidence, and execution gap commands.", no_args_is_help=True)
source_app = typer.Typer(
    help="Source PDF ingestion and protected CAS staging.",
    no_args_is_help=True,
)
document_app = typer.Typer(
    help="Semantic IR and editable projection commands.",
    no_args_is_help=True,
)
plugin_app = typer.Typer(help="Registered course & verifier plugin commands.", no_args_is_help=True)
profile_app = typer.Typer(help="Environment & host runtime profile checks.", no_args_is_help=True)
mcp_app = typer.Typer(help="Official MCP server transports.", no_args_is_help=True)

app.add_typer(service_app, name="service")
app.add_typer(workspace_app, name="workspace")
app.add_typer(report_app, name="report")
app.add_typer(task_app, name="task")
app.add_typer(decision_app, name="decision")
app.add_typer(gap_app, name="gap")
app.add_typer(source_app, name="source")
app.add_typer(document_app, name="document")
app.add_typer(plugin_app, name="plugin")
app.add_typer(profile_app, name="profile")
app.add_typer(mcp_app, name="mcp")

_stdout_console = Console()
_stderr_console = Console(stderr=True)


def _exit_for_result(res: ResultEnvelope) -> ExitCode:
    if res.status == ResultStatus.ACCEPTED:
        return ExitCode.SUCCESS
    if res.diagnostics:
        return map_domain_error_to_exit_code(res.diagnostics[0].code)
    if res.status == ResultStatus.BLOCKED:
        return ExitCode.POLICY_BLOCKER
    if res.status == ResultStatus.CONFLICT:
        return ExitCode.REVISION_CONFLICT
    if res.status == ResultStatus.REJECTED:
        return ExitCode.INPUT_ERROR
    if res.status == ResultStatus.UNKNOWN:
        return ExitCode.UNKNOWN_OUTCOME
    return ExitCode.EXECUTION_FAILURE


def _emit_result(res: ResultEnvelope, *, json_output: bool) -> None:
    if json_output:
        typer.echo(res.model_dump_json())
    else:
        _stderr_console.print(f"[{res.status.value.upper()}] watermark={res.projection_watermark}")
        if res.diagnostics:
            for d in res.diagnostics:
                _stderr_console.print(f"  {d.code}: {d.reason}")
    code = _exit_for_result(res)
    if code != ExitCode.SUCCESS:
        raise typer.Exit(code=int(code))


def _emit_json_or_pretty(payload: object, *, json_output: bool, title: str = "Result") -> None:
    if json_output:
        typer.echo(json.dumps(payload, indent=None, sort_keys=True, default=str))
    else:
        _stdout_console.print(f"[bold]{title}[/bold]: {payload}")


def _client(data_dir: Path | None, actor_ref: str) -> IteraLabReportClient:
    return IteraLabReportClient.from_data_dir(data_dir, actor_ref=actor_ref)


@app.command("version")
def version_cmd(
    *,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit strict machine-readable JSON on stdout."),
    ] = False,
) -> None:
    """Show package, Python, platform, and SQLite runtime versions."""
    probe = HostSystemProbe()
    report = collect_version_report(probe)
    if json_output:
        typer.echo(report.model_dump_json())
    else:
        _stdout_console.print(
            f"[bold]{report.package}[/bold] {report.version} "
            f"(CPython {report.python_version}, {report.platform}, SQLite {report.sqlite_version})"
        )


@app.command("doctor")
def doctor_cmd(
    *,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit strict machine-readable JSON on stdout."),
    ] = False,
) -> None:
    """Verify host toolchain, Typst renderer, OS isolation, and keyring readiness."""
    probe = HostSystemProbe()
    report = collect_doctor_report(probe)
    if json_output:
        typer.echo(report.model_dump_json())
    else:
        table = Table(title=f"ITERA Lab Report Doctor ({report.platform_profile})")
        table.add_column("Check")
        table.add_column("Status")
        table.add_column("Summary")
        table.add_column("Detail")
        for item in report.probes:
            table.add_row(item.check_id, item.status.value.upper(), item.summary, item.detail)
        _stdout_console.print(table)

    if report.overall_status == CheckStatus.FAIL:
        raise typer.Exit(code=ExitCode.EXECUTION_FAILURE)
    if report.overall_status == CheckStatus.BLOCKED:
        raise typer.Exit(code=ExitCode.POLICY_BLOCKER)


@app.command("init")
def init_cmd(
    workspace_id: Annotated[str, typer.Option("--workspace-id")] = "ws_default",
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "human_operator",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Initialize ITERA Lab Report SQLite/CAS authority directory and owner workspace."""
    cli = _client(data_dir, actor_ref)
    res = cli.create_workspace(workspace_id=workspace_id)
    _emit_result(res, json_output=json_output)


@service_app.command("status")
def service_status_cmd(
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Inspect local Authority store watermark, active descriptor, and projection health."""
    cli = _client(data_dir, "human_operator")
    desc = read_runtime_connection_descriptor(cli.bundle.data_dir)
    info: dict[str, object] = {
        "data_dir": str(cli.bundle.data_dir),
        "db_path": str(cli.bundle.db_path),
        "projection_watermark": cli.bundle.event_store.get_projection_watermark(),
        "projections_consistent": cli.bundle.service.verify_projections(),
        "service_descriptor": dict(desc) if desc is not None else None,
    }
    _emit_json_or_pretty(info, json_output=json_output, title="Service Status")


@service_app.command("recover")
def service_recover_cmd(
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    apply_gc: Annotated[bool, typer.Option("--apply-gc")] = False,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Rebuild projections from canonical events, sweep expired leases, and run CAS GC."""
    cli = _client(data_dir, "human_operator")
    rebuilt_watermark = cli.bundle.service.rebuild_projections()
    swept = cli.bundle.runtime.sweep_expired_leases()
    gc_report = cli.bundle.service.run_cas_gc(dry_run=not apply_gc)
    payload = {
        "rebuilt_watermark": rebuilt_watermark,
        "swept_expired_leases": list(swept),
        "cas_gc": asdict(gc_report),
    }
    _emit_json_or_pretty(payload, json_output=json_output, title="Recovery Report")


@service_app.command("backup")
def service_backup_cmd(
    backup_dir: Annotated[Path, typer.Argument()],
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Create a verified online SQLite+CAS backup excluding erased sensitive blobs."""
    cli = _client(data_dir, "human_operator")
    try:
        manifest = backup_authority(cli.bundle.data_dir, backup_dir)
    except DomainError as exc:
        if json_output:
            typer.echo(json.dumps({"error": exc.code, "reason": exc.message}))
        raise typer.Exit(code=int(map_domain_error_to_exit_code(exc.code))) from exc
    _emit_json_or_pretty(asdict(manifest), json_output=json_output, title="Backup Manifest")


@service_app.command("restore")
def service_restore_cmd(
    backup_dir: Annotated[Path, typer.Argument()],
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Restore SQLite+CAS backup enforcing erasure barriers and projection consistency."""
    cli = _client(data_dir, "human_operator")
    try:
        res = restore_authority(backup_dir, cli.bundle.data_dir)
    except DomainError as exc:
        if json_output:
            typer.echo(json.dumps({"error": exc.code, "reason": exc.message}))
        raise typer.Exit(code=int(map_domain_error_to_exit_code(exc.code))) from exc
    _emit_json_or_pretty(asdict(res), json_output=json_output, title="Restore Result")


@service_app.command("start")
def service_start_cmd(
    host: Annotated[str, typer.Option("--host")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port")] = 0,
    tls_cert: Annotated[Path | None, typer.Option("--tls-cert")] = None,
    tls_key: Annotated[Path | None, typer.Option("--tls-key")] = None,
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    duration_seconds: Annotated[float, typer.Option("--duration-seconds")] = 0.0,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Start authenticated Authority HTTP(S) runtime failing closed on non-TLS remote bind."""
    try:
        ensure_bind_security(host, tls_certfile=tls_cert, tls_keyfile=tls_key)
        cli = _client(data_dir, "human_operator")
        srv = start_authority_http_server(
            cli.bundle.runtime,
            host=host,
            port=port,
            tls_certfile=tls_cert,
            tls_keyfile=tls_key,
        )
    except DomainError as exc:
        if json_output:
            typer.echo(json.dumps({"error": exc.code, "reason": exc.message}))
        else:
            _stderr_console.print(f"[red]{exc.code}[/red]: {exc.message}")
        raise typer.Exit(code=int(map_domain_error_to_exit_code(exc.code))) from exc

    try:
        _emit_json_or_pretty(
            {"base_url": srv.base_url, "pid": os.getpid()},
            json_output=json_output,
            title="Authority Listening",
        )
        if duration_seconds > 0.0:
            time.sleep(duration_seconds)
        else:
            while True:
                time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        srv.stop()


@workspace_app.command("create")
def workspace_create_cmd(
    workspace_id: Annotated[str, typer.Argument()],
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "human_operator",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Create a new workspace root."""
    res = _client(data_dir, actor_ref).create_workspace(workspace_id=workspace_id)
    _emit_result(res, json_output=json_output)


@workspace_app.command("semester-add")
def semester_add_cmd(
    workspace_id: Annotated[str, typer.Option("--workspace-id")],
    semester_id: Annotated[str, typer.Option("--semester-id")],
    label: Annotated[str, typer.Option("--label")],
    expected_ws_rev: Annotated[int, typer.Option("--expected-ws-rev")] = 1,
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "human_operator",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Create a semester inside an existing workspace."""
    res = _client(data_dir, actor_ref).create_semester(
        workspace_id=workspace_id,
        semester_id=semester_id,
        label=label,
        expected_workspace_revision=expected_ws_rev,
    )
    _emit_result(res, json_output=json_output)


@workspace_app.command("course-add")
def course_add_cmd(
    semester_id: Annotated[str, typer.Option("--semester-id")],
    course_instance_id: Annotated[str, typer.Option("--course-id")],
    course_key: Annotated[str, typer.Option("--course-key")],
    academic_policy: Annotated[
        AcademicPolicyStatus, typer.Option("--academic-policy")
    ] = AcademicPolicyStatus.ALLOWED,
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "human_operator",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Register a course instance scoped to a semester."""
    res = _client(data_dir, actor_ref).create_course(
        semester_id=semester_id,
        course_instance_id=course_instance_id,
        course_key=course_key,
        academic_policy=academic_policy,
    )
    _emit_result(res, json_output=json_output)


@report_app.command("create")
def report_create_cmd(
    course_instance_id: Annotated[str, typer.Option("--course-id")],
    report_id: Annotated[str, typer.Option("--report-id")],
    module_id: Annotated[str, typer.Option("--module-id")] = "mod1",
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "human_operator",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Create a lab report inside a course instance."""
    res = _client(data_dir, actor_ref).create_report(
        course_instance_id=course_instance_id,
        report_id=report_id,
        module_id=module_id,
    )
    _emit_result(res, json_output=json_output)


@report_app.command("status")
def report_status_cmd(
    report_id: Annotated[str, typer.Argument()],
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Show report projection, task coverage, open gaps, and pending decisions."""
    cli = _client(data_dir, "human_operator")
    try:
        ov = cli.get_report_overview(report_id)
    except DomainError as exc:
        if json_output:
            typer.echo(json.dumps({"error": exc.code, "reason": exc.message}))
        else:
            _stderr_console.print(f"[red]{exc.code}[/red]: {exc.message}")
        raise typer.Exit(code=int(map_domain_error_to_exit_code(exc.code))) from exc

    payload: dict[str, object] = {
        "report_id": ov.report_id,
        "report_state": ov.report_state,
        "projection_watermark": ov.projection_watermark,
        "total_tasks": ov.total_tasks,
        "verified_tasks": ov.verified_tasks,
        "coverage_ratio": ov.coverage_ratio,
        "open_gaps": [dict(g) for g in ov.open_gaps],
        "pending_decisions": [dict(d) for d in ov.pending_decisions],
        "tasks": [dict(t) for t in ov.tasks],
    }
    _emit_json_or_pretty(payload, json_output=json_output, title=f"Report {report_id}")


@report_app.command("transition")
def report_transition_cmd(
    report_id: Annotated[str, typer.Argument()],
    new_state: Annotated[str, typer.Option("--state")],
    expected_rev: Annotated[int, typer.Option("--expected-rev")],
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "human_operator",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Transition report lifecycle state."""
    res = _client(data_dir, actor_ref).transition_report(
        report_id=report_id,
        new_state=new_state,
        expected_report_revision=expected_rev,
    )
    _emit_result(res, json_output=json_output)


@task_app.command("add")
def task_add_cmd(
    report_id: Annotated[str, typer.Option("--report-id")],
    task_id: Annotated[str, typer.Option("--task-id")],
    kind: Annotated[str, typer.Option("--kind")] = "verify",
    expected_rev: Annotated[int, typer.Option("--expected-rev")] = 1,
    risk: Annotated[RiskTier, typer.Option("--risk")] = RiskTier.LOW,
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "human_operator",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Add a task node to a report execution DAG."""
    res = _client(data_dir, actor_ref).add_task(
        report_id=report_id,
        task_id=task_id,
        kind=kind,
        expected_report_revision=expected_rev,
        risk=risk,
    )
    _emit_result(res, json_output=json_output)


@task_app.command("refresh")
def task_refresh_cmd(
    report_id: Annotated[str, typer.Argument()],
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "human_operator",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Recompute task readiness across verified dependencies and gaps."""
    res = _client(data_dir, actor_ref).refresh_task_readiness(report_id=report_id)
    _emit_result(res, json_output=json_output)


@gap_app.command("record")
def gap_record_cmd(
    report_id: Annotated[str, typer.Option("--report-id")],
    gap_id: Annotated[str, typer.Option("--gap-id")],
    severity: Annotated[str, typer.Option("--severity")] = "hard_blocker",
    reason: Annotated[str, typer.Option("--reason")] = "Missing verified source",
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "human_operator",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    waivable: Annotated[bool, typer.Option("--waivable")] = False,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Record a tracked academic, source, or security gap."""
    res = _client(data_dir, actor_ref).record_gap(
        report_id=report_id,
        gap_id=gap_id,
        severity=severity,
        reason=reason,
        waivable=waivable,
    )
    _emit_result(res, json_output=json_output)


@decision_app.command("open")
def decision_open_cmd(
    decision_id: Annotated[str, typer.Option("--decision-id")],
    report_id: Annotated[str, typer.Option("--report-id")],
    prompt: Annotated[str, typer.Option("--prompt")],
    option_a: Annotated[str, typer.Option("--option")] = "Approve",
    option_b: Annotated[str, typer.Option("--alt")] = "Reject",
    expected_report_rev: Annotated[int, typer.Option("--expected-rev")] = 1,
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "human_operator",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Open a governed Decision Inbox entry anchored to report revision."""
    res = _client(data_dir, actor_ref).open_decision(
        decision_id=decision_id,
        report_id=report_id,
        prompt=prompt,
        options=[option_a, option_b],
        impacted_task_ids=[],
        base_revisions={f"report:{report_id}": expected_report_rev},
    )
    _emit_result(res, json_output=json_output)


@decision_app.command("resolve")
def decision_resolve_cmd(
    decision_id: Annotated[str, typer.Option("--decision-id")],
    selected_option: Annotated[str, typer.Option("--option")],
    report_id: Annotated[str, typer.Option("--report-id")],
    expected_report_rev: Annotated[int, typer.Option("--expected-rev")],
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "human_operator",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Resolve a pending Decision Inbox item against its exact base revision."""
    res = _client(data_dir, actor_ref).resolve_decision(
        decision_id=decision_id,
        selected_option=selected_option,
        expected_base_revisions={f"report:{report_id}": expected_report_rev},
    )
    _emit_result(res, json_output=json_output)


@source_app.command("ingest-pdf")
def source_ingest_pdf_cmd(
    pdf_path: Annotated[Path, typer.Argument()],
    source_id: Annotated[str, typer.Option("--source-id")] = "src_cli",
    version: Annotated[str, typer.Option("--version")] = "1.0.0",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Extract page-linked source fragments and OCR gap diagnostics from a PDF."""
    cli = _client(data_dir, "human_operator")
    try:
        res = cli.ingest_source_pdf(pdf_path, source_id=source_id, version=version)
    except DomainError as exc:
        if json_output:
            typer.echo(json.dumps({"error": exc.code, "reason": exc.message}))
        raise typer.Exit(code=int(map_domain_error_to_exit_code(exc.code))) from exc
    payload: dict[str, object] = {
        "source_id": res.source_id,
        "version": res.version,
        "page_count": res.page_count,
        "fragments": len(res.fragments),
        "low_coverage_pages": list(res.low_coverage_pages),
        "ocr_unavailable_pages": list(res.ocr_unavailable_pages),
    }
    _emit_json_or_pretty(payload, json_output=json_output, title="Ingested PDF")


@app.command("produce")
def produce_cmd(
    report_id: Annotated[str, typer.Option("--report-id")],
    title: Annotated[str, typer.Option("--title")] = "Laporan Praktikum",
    student_name: Annotated[
        str,
        typer.Option("--student-name", help="Student full name printed on report cover."),
    ] = "[REAL DATA: STUDENT_NAME]",
    student_nim: Annotated[
        str,
        typer.Option("--student-nim", help="Student NIM identifier printed on report cover."),
    ] = "[REAL DATA: STUDENT_NIM]",
    class_label: Annotated[
        str,
        typer.Option("--class-label", help="Course class label printed on report cover."),
    ] = "RA",
    assistant: Annotated[
        str,
        typer.Option("--assistant", help="Lab assistant name listed on report cover."),
    ] = "[REAL DATA: ASSISTANT]",
    out_dir: Annotated[Path, typer.Option("--out-dir")] = Path("./dist"),
    paper_format: Annotated[str, typer.Option("--paper-format")] = "B5",
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Composite render -> SVG/margin verification -> ZIP packager pipeline."""
    cli = _client(data_dir, "human_operator")
    out_resolved = out_dir.resolve()
    out_resolved.mkdir(parents=True, exist_ok=True)
    is_b5 = paper_format.upper() == "B5"
    base = TemplateLayer(
        layer_name="itera-base",
        version="1.0.0",
        fields={
            "paper_format": "B5" if is_b5 else "A4",
            "page_width_mm": 176.0 if is_b5 else 210.0,
            "page_height_mm": 250.0 if is_b5 else 297.0,
            "margin_top_pt": 72.0,
            "margin_bottom_pt": 72.0,
            "margin_left_pt": 72.0,
            "margin_right_pt": 72.0,
            "max_table_width_mm": 125.0 if is_b5 else 155.0,
            "min_body_font_pt": 12.0,
            "body_font_family": "Liberation Serif",
            "line_leading_em": 0.75,
            "paragraph_spacing_em": 0.75,
            "required_sections": ("summary",),
        },
        overridable_fields=frozenset(),
    )
    course = TemplateLayer(
        layer_name="course-default",
        version="1.0.0",
        fields={},
        overridable_fields=frozenset(),
    )
    tpl = compose_template_config(
        template_id="cli-produce",
        version="1.0.0",
        institution_base=base,
        course_layer=course,
    )
    staged_student = cli.bundle.service.stage_protected_bytes(
        json.dumps({"name": student_name, "nim": student_nim}).encode("utf-8"),
        domain=ProtectionDomain.SENSITIVE,
        content_type="application/json",
    )
    doc = SemanticDocument(
        ir_version="1.0.0",
        document_id=f"doc_{report_id}",
        revision=1,
        template_pin=tpl.composition_digest,
        metadata=DocumentMetadata(
            report_id=report_id,
            course_key="computer-networks",
            module_number="1",
            title=title,
            cover_title=title,
            inner_title=title,
            date_label="2026-12-02",
            session=1,
            student_protected_ref=staged_student.protected_ref,
            class_label=class_label,
            assistants=(assistant,) if assistant else (),
            course_name="ITERA Informatics",
        ),
        sections=(
            SectionNode(
                node_id="s_summary",
                section_key="summary",
                heading="Ringkasan",
                children=(
                    ParagraphNode(
                        node_id="p_1",
                        runs=(
                            TextRun(text="Dokumen dihasilkan melalui pipeline itera-lab-report."),
                        ),
                    ),
                ),
            ),
        ),
    )
    try:
        artifact = cli.bundle.typst_renderer.render(
            doc,
            tpl,
            build_root=out_resolved / "build",
            output_pdf=out_resolved / f"{report_id}.pdf",
            output_svg_dir=out_resolved / "svg",
            staged_assets={},
            student_display_fields={"name": student_name, "nim": student_nim},
        )
        ver = cli.bundle.doc_verifier.verify(artifact, tpl)
    except DomainError as exc:
        if json_output:
            typer.echo(json.dumps({"error": exc.code, "reason": exc.message}))
        else:
            _stderr_console.print(f"[red]{exc.code}[/red]: {exc.message}")
        raise typer.Exit(code=int(map_domain_error_to_exit_code(exc.code))) from exc

    if not ver.passed:
        reasons = ver.placeholder_violations or ver.overflow_violations or ver.errors
        reason_text = (
            "; ".join(reasons) if reasons else "Rendered document failed verification gate"
        )
        if json_output:
            typer.echo(json.dumps({"error": "VALIDATION_ERROR", "reason": reason_text}))
        else:
            _stderr_console.print(f"[red]VALIDATION_ERROR[/red]: {reason_text}")
        raise typer.Exit(code=int(ExitCode.INPUT_ERROR))

    try:
        pkg = cli.bundle.zip_packager.package(
            pdf_path=artifact.pdf_path,
            output_zip=out_resolved / f"{report_id}.zip",
            pdf_archive_name=f"{report_id}.pdf",
        )
    except DomainError as exc:
        if json_output:
            typer.echo(json.dumps({"error": exc.code, "reason": exc.message}))
        else:
            _stderr_console.print(f"[red]{exc.code}[/red]: {exc.message}")
        raise typer.Exit(code=int(map_domain_error_to_exit_code(exc.code))) from exc

    summary_payload = {
        "pdf_path": str(artifact.pdf_path),
        "zip_path": str(pkg.zip_path),
        "page_count": ver.page_count,
        "verified": ver.passed and pkg.pdf_digest_verified,
        "pdf_sha256": artifact.pdf_sha256,
        "zip_sha256": pkg.zip_sha256,
    }
    _emit_json_or_pretty(summary_payload, json_output=json_output, title="Produce Summary")


@plugin_app.command("list")
def plugin_list_cmd(
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """List registered built-in course/tool plugin manifests."""
    cli = _client(None, "human_operator")
    manifests = [m.model_dump(mode="json") for m in cli.bundle.plugins.list_manifests()]
    _emit_json_or_pretty(manifests, json_output=json_output, title="Registered Plugins")


@profile_app.command("doctor")
def profile_doctor_cmd(
    *,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Alias running host profile readiness diagnostics."""
    doctor_cmd(json_output=json_output)


@app.command("tui")
def tui_cmd(
    report_id: Annotated[str, typer.Option("--report-id")],
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "human_operator",
) -> None:
    """Launch keyboard-accessible Textual operator console."""
    tui_app = IteraLabReportOperatorApp(
        client=_client(data_dir, actor_ref),
        report_id=report_id,
    )
    tui_app.run()


@mcp_app.command("stdio")
def mcp_stdio_cmd(
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "mcp_external_agent",
) -> None:
    """Start official MCP stdio server scoped to explicit external agent identity."""
    serve_mcp_stdio(_client(data_dir, actor_ref))


@mcp_app.command("http")
def mcp_http_cmd(
    host: Annotated[str, typer.Option("--host")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port")] = 8765,
    tls_cert: Annotated[Path | None, typer.Option("--tls-cert")] = None,
    tls_key: Annotated[Path | None, typer.Option("--tls-key")] = None,
    data_dir: Annotated[Path | None, typer.Option("--data-dir")] = None,
    actor_ref: Annotated[str, typer.Option("--actor-ref")] = "mcp_external_agent",
) -> None:
    """Start authenticated MCP streamable HTTP transport (TLS required off loopback)."""
    try:
        serve_mcp_http(
            _client(data_dir, actor_ref),
            host=host,
            port=port,
            tls_certfile=tls_cert,
            tls_keyfile=tls_key,
        )
    except DomainError as exc:
        _stderr_console.print(f"[red]{exc.code}[/red]: {exc.message}")
        raise typer.Exit(code=int(map_domain_error_to_exit_code(exc.code))) from exc


def main() -> None:
    """Console script entrypoint."""
    app()
