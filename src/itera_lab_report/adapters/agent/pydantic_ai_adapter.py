"""Optional pydantic-ai-slim embedded agent adapter with fail-closed policy enforcement."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any, Protocol

from itera_lab_report.contracts import ResultEnvelope, ResultStatus
from itera_lab_report.domain.errors import DomainError


class AgentClientPort(Protocol):
    """Minimal client contract required by the embedded agent adapter."""

    def add_task(
        self,
        *,
        report_id: str,
        task_id: str,
        kind: str,
        expected_report_revision: int,
    ) -> ResultEnvelope: ...


@dataclass(frozen=True, slots=True)
class EmbeddedPlanProposal:
    """Outcome of asking the optional embedded agent to add/record a plan item."""

    summary: str
    command_result: ResultEnvelope


def is_pydantic_ai_available() -> bool:
    """Return True when the optional ``[agent]`` extra (pydantic_ai) is importable."""
    try:
        importlib.import_module("pydantic_ai")
    except ImportError:
        return False
    else:
        return True


def create_embedded_assistant(
    client: AgentClientPort,
    *,
    model: object = "test",
) -> Any:
    """Construct a pydantic_ai Agent whose tools strictly route through ``client``."""
    try:
        pai = importlib.import_module("pydantic_ai")
    except ImportError as exc:
        raise DomainError(
            "TOOL_MISSING",
            "Optional [agent] extra (pydantic-ai-slim) is not installed; use external MCP mode",
        ) from exc

    agent = pai.Agent(
        model,
        system_prompt=(
            "You assist with ITERA Lab Report report planning via authoritative tools only. "
            "Never bypass academic policy or fabricate evidence."
        ),
    )

    @agent.tool_plain
    def add_task_tool(report_id: str, task_id: str, expected_report_revision: int) -> str:
        res = client.add_task(
            report_id=report_id,
            task_id=task_id,
            kind="draft",
            expected_report_revision=expected_report_revision,
        )
        return res.model_dump_json()

    return agent


def run_guarded_planning_turn(
    client: AgentClientPort,
    *,
    report_id: str,
    task_id: str,
    expected_report_revision: int,
) -> EmbeddedPlanProposal:
    """Attempt guarded planning action via embedded actor; enforces identical policy gates."""
    res = client.add_task(
        report_id=report_id,
        task_id=task_id,
        kind="draft",
        expected_report_revision=expected_report_revision,
    )
    if res.status == ResultStatus.ACCEPTED:
        summary = f"Planned task {task_id!r} on report {report_id!r}"
    else:
        reason = res.diagnostics[0].reason if res.diagnostics else str(res.blockers)
        summary = f"Blocked/Rejected ({res.status.value}): {reason}"
    return EmbeddedPlanProposal(summary=summary, command_result=res)
