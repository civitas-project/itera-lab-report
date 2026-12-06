"""Built-in Computer Networks course plugin (B5, deterministic VLSM/wildcard verification)."""

from __future__ import annotations

import ipaddress
import json
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from itera_lab_report.contracts.worker import PluginManifestContract, PluginTier, ResourceLimits
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ir import ComposedTemplate, TemplateLayer, compose_template_config
from itera_lab_report.domain.values import JsonValue, canonical_sha256_hex
from itera_lab_report.plugins.registry import PluginExecutionResult

if TYPE_CHECKING:
    from collections.abc import Sequence

    from itera_lab_report.plugins.registry import PluginInvocationContext

CN_PLUGIN_ID = "itera_lab_report.course.computer_networks"
CN_MANIFEST = PluginManifestContract(
    plugin_id=CN_PLUGIN_ID,
    version="1.0.0",
    api_version="1.0.0",
    plugin_hash=canonical_sha256_hex({"plugin_id": CN_PLUGIN_ID, "version": "1.0.0"}),
    course_keys=("computer-networks",),
    tier=PluginTier.TIER_0_NATIVE,
    requested_capabilities=("produce", "verify", "verify_vlsm"),
    supported_platforms=("linux-x86_64",),
    declared_tools={"packettracer": "manual_external_simulator"},
    resource_limits=ResourceLimits(max_wall_seconds=15.0, max_memory_mb=256),
)


@dataclass(frozen=True, slots=True)
class VlsmAllocation:
    """Single subnet block claim to verify mathematically via ``ipaddress``."""

    name: str
    cidr: str
    expected_hosts: int = 0
    expected_ospf_wildcard: str | None = None


@dataclass(frozen=True, slots=True)
class VlsmVerificationRow:
    """Deterministic mathematical facts computed for one verified IPv4 subnet."""

    name: str
    cidr: str
    network_address: str
    broadcast_address: str
    netmask: str
    wildcard_mask: str
    usable_hosts: int
    first_usable: str
    last_usable: str


@dataclass(frozen=True, slots=True)
class NetworkVerificationReport:
    """Result of validating VLSM subnet containment, overlaps, and OSPF wildcards."""

    passed: bool
    parent_cidr: str
    rows: tuple[VlsmVerificationRow, ...]
    violations: tuple[str, ...]
    external_simulator_blocker: str | None = None


def computer_networks_template_config(
    *,
    version: str = "1.0.0",
    course_fields: dict[str, JsonValue] | None = None,
) -> ComposedTemplate:
    """Build composed B5 ITERA template locked for Computer Networks."""
    base = TemplateLayer(
        layer_name="itera-b5-base",
        version=version,
        fields={
            "paper_format": "B5",
            "page_width_mm": 176.0,
            "page_height_mm": 250.0,
            "margin_top_pt": 72.0,
            "margin_bottom_pt": 72.0,
            "margin_left_pt": 72.0,
            "margin_right_pt": 72.0,
            "max_table_width_mm": 125.0,
            "min_body_font_pt": 12.0,
            "body_font_family": "Liberation Serif",
            "line_leading_em": 0.75,
            "paragraph_spacing_em": 0.75,
            "required_sections": ("summary", "documentation", "tools", "tasks", "references"),
        },
        overridable_fields=frozenset({"course_code", "course_name", "body_font_family"}),
    )
    course = TemplateLayer(
        layer_name="computer-networks-course",
        version=version,
        fields={
            "course_key": "computer-networks",
            "course_code": "IF25-21004",
            "course_name": "Jaringan Komputer",
            **(course_fields or {}),
        },
        overridable_fields=frozenset(),
    )
    return compose_template_config(
        template_id="itera-b5-computer-networks",
        version=version,
        institution_base=base,
        course_layer=course,
    )


def verify_vlsm_plan(
    parent_cidr: str,
    allocations: Sequence[VlsmAllocation],
    *,
    has_manual_simulator_evidence: bool = False,
) -> NetworkVerificationReport:
    """Validate VLSM allocations against ``parent_cidr`` without overlaps."""
    if not allocations:
        return NetworkVerificationReport(
            passed=False,
            parent_cidr=parent_cidr,
            rows=(),
            violations=("VLSM plan is empty: at least one allocation is required",),
            external_simulator_blocker=(
                None
                if has_manual_simulator_evidence
                else "BLK-TOOLS-EXTERNAL: manual simulator evidence missing"
            ),
        )
    try:
        parent_net = ipaddress.IPv4Network(parent_cidr, strict=True)
    except ValueError as exc:
        raise DomainError(
            "VALIDATION_ERROR",
            f"Invalid parent CIDR {parent_cidr!r}: {exc}",
        ) from exc

    violations: list[str] = []
    parsed_nets: list[tuple[VlsmAllocation, ipaddress.IPv4Network]] = []
    rows: list[VlsmVerificationRow] = []

    for alloc in allocations:
        try:
            net = ipaddress.IPv4Network(alloc.cidr, strict=True)
        except ValueError as exc:
            violations.append(f"Subnet {alloc.name!r} invalid CIDR {alloc.cidr!r}: {exc}")
            continue
        if not net.subnet_of(parent_net):
            violations.append(
                f"Subnet {alloc.name!r} ({net}) falls outside parent block {parent_net}"
            )
        parsed_nets.append((alloc, net))

        hosts_cap = max(0, net.num_addresses - 2) if net.prefixlen <= 30 else net.num_addresses
        if alloc.expected_hosts > 0 and hosts_cap < alloc.expected_hosts:
            violations.append(
                f"Subnet {alloc.name!r} capacity {hosts_cap} < required {alloc.expected_hosts}"
            )
        wildcard = str(net.hostmask)
        if alloc.expected_ospf_wildcard is not None and alloc.expected_ospf_wildcard != wildcard:
            violations.append(
                f"Subnet {alloc.name!r} OSPF wildcard mismatch: "
                f"got {alloc.expected_ospf_wildcard!r}, expected {wildcard!r}"
            )

        first_u = str(net.network_address + 1) if net.prefixlen <= 30 else str(net.network_address)
        last_u = (
            str(net.broadcast_address - 1) if net.prefixlen <= 30 else str(net.broadcast_address)
        )
        rows.append(
            VlsmVerificationRow(
                name=alloc.name,
                cidr=str(net),
                network_address=str(net.network_address),
                broadcast_address=str(net.broadcast_address),
                netmask=str(net.netmask),
                wildcard_mask=wildcard,
                usable_hosts=hosts_cap,
                first_usable=first_u,
                last_usable=last_u,
            )
        )

    # O05: sorted interval sweep — report every overlapping pair in
    # O(n log n + k) instead of pairwise O(n^2) comparisons. Intervals are
    # sorted by network address; an active interval whose broadcast precedes
    # the current network start can never overlap later starts.
    ordered_nets = sorted(
        parsed_nets, key=lambda item: (int(item[1].network_address), int(item[1].broadcast_address))
    )
    active: list[tuple[VlsmAllocation, ipaddress.IPv4Network]] = []
    for alloc, net in ordered_nets:
        active = [
            item for item in active if int(item[1].broadcast_address) >= int(net.network_address)
        ]
        for prev_alloc, prev_net in active:
            violations.append(
                f"Subnet overlap between {alloc.name!r} ({net}) "
                f"and {prev_alloc.name!r} ({prev_net})"
            )
        active.append((alloc, net))

    sim_blocker = (
        None
        if has_manual_simulator_evidence
        else (
            "BLK-TOOLS-EXTERNAL: Cisco Packet Tracer lacks headless deterministic verification; "
            "manual simulator screenshot/config evidence must be staged before finalization"
        )
    )
    return NetworkVerificationReport(
        passed=(len(violations) == 0 and sim_blocker is None),
        parent_cidr=str(parent_net),
        rows=tuple(rows),
        violations=tuple(violations),
        external_simulator_blocker=sim_blocker,
    )


def _simulator_evidence_sufficient(evidence: object) -> bool:
    """Require concrete simulator evidence, not a bare attestation flag."""
    if isinstance(evidence, dict):
        tool = str(evidence.get("tool", "")).strip()
        has_artifact_ref = any(
            isinstance(evidence.get(k), str) and str(evidence.get(k)).strip()
            for k in ("config_digest", "screenshot_ref", "config_ref", "evidence_ref")
        )
        return bool(tool) and has_artifact_ref
    if isinstance(evidence, str):
        return bool(evidence.strip())
    return False


def handle_cn_plugin(ctx: PluginInvocationContext) -> PluginExecutionResult:
    """Plugin invocation handler verifying JSON VLSM specs staged inside ``ctx.input_dir``."""
    spec_path = ctx.input_dir / "spec.json"
    if not spec_path.is_file():
        return PluginExecutionResult(
            plugin_id=CN_PLUGIN_ID,
            capability_name=ctx.capability_name,
            outcome="failed",
            diagnostics=("Missing spec.json input for computer-networks verification",),
        )
    raw = json.loads(spec_path.read_text(encoding="utf-8"))
    parent_cidr = str(raw.get("parent_cidr", "192.0.2.0/24"))
    allocs = [
        VlsmAllocation(
            name=str(item["name"]),
            cidr=str(item["cidr"]),
            expected_hosts=int(item.get("expected_hosts", 0)),
            expected_ospf_wildcard=(
                str(item["expected_ospf_wildcard"])
                if item.get("expected_ospf_wildcard") is not None
                else None
            ),
        )
        for item in raw.get("allocations", [])
    ]
    # A bare boolean attestation is not simulator evidence: require concrete
    # staged evidence content (tool + config/screenshot references).
    sim_evidence = raw.get("simulator_evidence")
    has_manual = _simulator_evidence_sufficient(sim_evidence)
    report = verify_vlsm_plan(parent_cidr, allocs, has_manual_simulator_evidence=has_manual)
    out_bytes = json.dumps(
        {
            "passed": report.passed,
            "parent_cidr": report.parent_cidr,
            "violations": list(report.violations),
            "external_simulator_blocker": report.external_simulator_blocker,
            "rows": [asdict(r) for r in report.rows],
        },
        sort_keys=True,
    ).encode("utf-8")
    diags = list(report.violations)
    if report.external_simulator_blocker:
        diags.append(report.external_simulator_blocker)
    return PluginExecutionResult(
        plugin_id=CN_PLUGIN_ID,
        capability_name=ctx.capability_name,
        outcome="verified" if report.passed else "failed",
        output_artifacts={"cn_vlsm_report.json": out_bytes},
        diagnostics=tuple(diags),
        telemetry={"row_count": len(report.rows)},
    )
