"""Pure versioned event/schema upcaster chain preserving stored event immutability."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.events import CURRENT_EVENT_SCHEMA_VERSION, EventEnvelope, EventKind
from itera_lab_report.domain.ids import SchemaVersion
from itera_lab_report.domain.values import AcademicPolicyStatus, JsonValue, freeze_value

if TYPE_CHECKING:
    from collections.abc import Mapping


type UpcasterFn = Callable[[EventEnvelope], EventEnvelope]


class UpcasterRegistry:
    """Deterministic multi-hop upcaster registry upgrading historical event schemas."""

    def __init__(self) -> None:
        self._steps: dict[tuple[EventKind, SchemaVersion], tuple[SchemaVersion, UpcasterFn]] = {}

    def register(
        self,
        *,
        event_kind: EventKind,
        from_version: SchemaVersion,
        to_version: SchemaVersion,
        fn: UpcasterFn,
    ) -> None:
        """Register an explicit monotonic step from ``from_version`` to ``to_version``."""
        if (to_version.major, to_version.minor, to_version.patch) <= (
            from_version.major,
            from_version.minor,
            from_version.patch,
        ):
            raise DomainError(
                "VALIDATION_ERROR",
                f"Upcaster step must increase version ({from_version} -> {to_version})",
            )
        self._steps[(event_kind, from_version)] = (to_version, fn)

    def upcast(self, envelope: EventEnvelope, *, max_hops: int = 16) -> EventEnvelope:
        """Apply registered upcaster steps lazily without mutating stored rows."""
        current = envelope
        hops = 0
        while (current.event_kind, current.schema_version) in self._steps:
            if hops >= max_hops:
                raise DomainError(
                    "CORRUPT_EVENT",
                    (
                        "Upcaster cycle detected for "
                        f"{current.event_kind.value}@{current.schema_version}"
                    ),
                )
            to_ver, fn = self._steps[(current.event_kind, current.schema_version)]
            upgraded = fn(current)
            current = replace(upgraded, schema_version=to_ver)
            hops += 1
        return current


def _upcast_workspace_created_0_9_to_1_0(ev: EventEnvelope) -> EventEnvelope:
    payload: dict[str, JsonValue] = dict(ev.payload)
    if "active_profile_id" not in payload:
        payload["active_profile_id"] = "linux-x86_64"
    frozen = freeze_value(payload)
    if not isinstance(frozen, dict) and not hasattr(frozen, "items"):
        raise DomainError("CORRUPT_EVENT", "Upcasted payload must remain mapping")
    return replace(
        ev,
        schema_version=CURRENT_EVENT_SCHEMA_VERSION,
        payload=frozen,  # type: ignore[arg-type]
    )


def _upcast_course_created_0_9_to_1_0(ev: EventEnvelope) -> EventEnvelope:
    payload: dict[str, JsonValue] = dict(ev.payload)
    if "academic_policy" not in payload:
        payload["academic_policy"] = AcademicPolicyStatus.UNKNOWN.value
    if "plugin_pin" not in payload:
        payload["plugin_pin"] = "1.0.0"
    frozen = freeze_value(payload)
    return replace(
        ev,
        schema_version=CURRENT_EVENT_SCHEMA_VERSION,
        payload=frozen,  # type: ignore[arg-type]
    )


def _upcast_report_created_0_9_to_1_0(ev: EventEnvelope) -> EventEnvelope:
    payload: dict[str, JsonValue] = dict(ev.payload)
    if "policy_status" not in payload:
        payload["policy_status"] = AcademicPolicyStatus.UNKNOWN.value
    if "template_version" not in payload:
        payload["template_version"] = "1.0.0"
    frozen = freeze_value(payload)
    return replace(
        ev,
        schema_version=CURRENT_EVENT_SCHEMA_VERSION,
        payload=frozen,  # type: ignore[arg-type]
    )


def build_default_upcaster_registry() -> UpcasterRegistry:
    """Create registry handling historical v0.9.0 events cleanly up to v1.0.0."""
    reg = UpcasterRegistry()
    v09 = SchemaVersion(0, 9, 0)
    v10 = CURRENT_EVENT_SCHEMA_VERSION
    reg.register(
        event_kind=EventKind.WORKSPACE_CREATED,
        from_version=v09,
        to_version=v10,
        fn=_upcast_workspace_created_0_9_to_1_0,
    )
    reg.register(
        event_kind=EventKind.COURSE_INSTANCE_CREATED,
        from_version=v09,
        to_version=v10,
        fn=_upcast_course_created_0_9_to_1_0,
    )
    reg.register(
        event_kind=EventKind.REPORT_CREATED,
        from_version=v09,
        to_version=v10,
        fn=_upcast_report_created_0_9_to_1_0,
    )
    return reg


DEFAULT_UPCASTER_REGISTRY = build_default_upcaster_registry()


def upcast_event(
    envelope: EventEnvelope,
    *,
    registry: UpcasterRegistry | None = None,
) -> EventEnvelope:
    """Upcast an event envelope using ``registry`` (defaults to ``DEFAULT_UPCASTER_REGISTRY``)."""
    active = registry or DEFAULT_UPCASTER_REGISTRY
    return active.upcast(envelope)


def upcast_raw_mapping_payload(payload: Mapping[str, JsonValue]) -> Mapping[str, JsonValue]:
    """Validate and freeze mapping payload after external migration."""
    frozen = freeze_value(dict(payload))
    if not hasattr(frozen, "items"):
        raise DomainError("CORRUPT_EVENT", "Upcasted payload must be a Mapping")
    return frozen  # type: ignore[return-value]
