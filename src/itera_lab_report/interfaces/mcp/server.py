"""Official MCP SDK server with adaptive context projections and authority validation."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from mcp.server import MCPServer

from itera_lab_report.contracts import CommandRequest
from itera_lab_report.domain.commands import CommandKind
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.values import RiskTier
from itera_lab_report.infrastructure.bootstrap import ensure_bind_security
from itera_lab_report.infrastructure.observability import correlated_span

if TYPE_CHECKING:
    from pathlib import Path

    from itera_lab_report.interfaces.sdk.client import IteraLabReportClient


def create_itera_lab_report_mcp_server(
    client: IteraLabReportClient,
    *,
    max_events_budget: int = 20,
) -> MCPServer:
    """Build official ``mcp.server.MCPServer`` routing all mutations through Authority."""
    server = MCPServer(
        name="itera-lab-report",
        version="0.1.0",
        instructions=(
            "ITERA Lab Report authoritative workflow tools. All mutations enforce policy grants, "
            "DAG cycles, and explicit revision checks."
        ),
    )

    @server.tool(
        description=(
            "Return bounded report overview with coverage ratio, open gaps, pending decisions, "
            "projection watermark, and event deltas since `changes_since_position`."
        )
    )
    def itera_lab_report_get_report_overview(
        report_id: str,
        changes_since_position: int = 0,
    ) -> dict[str, Any]:
        with correlated_span("mcp.get_report_overview", correlation_id="mcp", report_id=report_id):
            overview = client.get_report_overview(
                report_id,
                changes_since_position=changes_since_position,
                max_events=max_events_budget,
            )
            data = asdict(overview)
            data["open_gaps"] = [dict(g) for g in overview.open_gaps]
            data["pending_decisions"] = [dict(d) for d in overview.pending_decisions]
            data["tasks"] = [dict(t) for t in overview.tasks]
            data["changes_since_events"] = list(overview.changes_since_events)
            return data

    @server.tool(description="List projected DAG tasks and readiness states for a report.")
    def itera_lab_report_list_tasks(report_id: str) -> list[dict[str, Any]]:
        return [dict(row) for row in client.get_tasks(report_id)]

    @server.tool(description="List tracked academic, evidence, and execution gaps for a report.")
    def itera_lab_report_list_gaps(report_id: str) -> list[dict[str, Any]]:
        return [dict(row) for row in client.get_gaps(report_id)]

    @server.tool(description="List decision inbox entries bound to explicit base revisions.")
    def itera_lab_report_list_decisions(report_id: str) -> list[dict[str, Any]]:
        return [dict(row) for row in client.get_decisions(report_id)]

    @server.tool(description="Record an explicit academic or structural gap against a report.")
    def itera_lab_report_record_gap(
        report_id: str,
        gap_id: str,
        severity: str,
        reason: str,
        impacted_task_ids: list[str] | None = None,
        *,
        waivable: bool = False,
    ) -> dict[str, Any]:
        res = client.record_gap(
            report_id=report_id,
            gap_id=gap_id,
            severity=severity,
            reason=reason,
            impacted_task_ids=impacted_task_ids,
            waivable=waivable,
        )
        return res.model_dump(mode="json")

    @server.tool(
        description="Open a governed Decision Inbox item requiring explicit base revisions."
    )
    def itera_lab_report_open_decision(
        decision_id: str,
        report_id: str,
        prompt: str,
        options: list[str],
        impacted_task_ids: list[str],
        base_revisions: dict[str, int],
        required_risk: str = "low",
    ) -> dict[str, Any]:
        res = client.open_decision(
            decision_id=decision_id,
            report_id=report_id,
            prompt=prompt,
            options=options,
            impacted_task_ids=impacted_task_ids,
            base_revisions=base_revisions,
            required_risk=RiskTier(required_risk),
        )
        return res.model_dump(mode="json")

    @server.tool(
        description=(
            "Submit an authoritative ITERA Lab Report command routed through "
            "single-authority policy, revision, and protected-reference gates."
        )
    )
    def itera_lab_report_submit_command(
        command_kind: str,
        scope_ref: str,
        expected_revisions: dict[str, int],
        payload: dict[str, Any],
        command_id: str | None = None,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        cid = command_id or f"mcp_cmd_{uuid.uuid4().hex[:12]}"
        corr = correlation_id or f"mcp_corr_{uuid.uuid4().hex[:12]}"
        req = CommandRequest(
            command_id=cid,
            correlation_id=corr,
            scope_ref=scope_ref,
            expected_revisions=expected_revisions,
            command_kind=CommandKind(command_kind),
            payload=payload,
        )
        return client.submit_command(req).model_dump(mode="json")

    return server


def serve_mcp_stdio(client: IteraLabReportClient) -> None:
    """Run ITERA Lab Report MCP server over stdio."""
    server = create_itera_lab_report_mcp_server(client)
    server.run(transport="stdio")


def serve_mcp_http(
    client: IteraLabReportClient,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    tls_certfile: Path | None = None,
    tls_keyfile: Path | None = None,
) -> None:
    """Validate TLS bind policy before launching streamable HTTP MCP transport."""
    _ = port
    ensure_bind_security(host, tls_certfile=tls_certfile, tls_keyfile=tls_keyfile)
    if host not in ("127.0.0.1", "localhost", "::1") and (
        tls_certfile is None or tls_keyfile is None
    ):
        raise DomainError("SECURITY_ERROR", "Remote MCP transport requires TLS")
    server = create_itera_lab_report_mcp_server(client)
    server.run(transport="streamable-http")
