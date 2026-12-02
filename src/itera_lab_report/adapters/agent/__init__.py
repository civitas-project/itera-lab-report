"""Optional embedded pydantic-ai adapter obeying authority gates."""

from itera_lab_report.adapters.agent.pydantic_ai_adapter import (
    EmbeddedPlanProposal,
    create_embedded_assistant,
    is_pydantic_ai_available,
    run_guarded_planning_turn,
)

__all__ = [
    "EmbeddedPlanProposal",
    "create_embedded_assistant",
    "is_pydantic_ai_available",
    "run_guarded_planning_turn",
]
