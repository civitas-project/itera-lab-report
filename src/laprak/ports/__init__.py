"""Protocol ports owned by application and orchestration layers."""

from __future__ import annotations

from laprak.ports.clock import ClockPort, IdGeneratorPort
from laprak.ports.diagnostics import SystemProbePort
from laprak.ports.store import (
    CommandCommitResult,
    ErasureRecord,
    EventStorePort,
    GcReport,
    ProtectedStorePort,
    StagedBlobResult,
)

__all__ = [
    "ClockPort",
    "CommandCommitResult",
    "ErasureRecord",
    "EventStorePort",
    "GcReport",
    "IdGeneratorPort",
    "ProtectedStorePort",
    "StagedBlobResult",
    "SystemProbePort",
]
