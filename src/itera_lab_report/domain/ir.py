"""Canonical Semantic IR, template composition contract, and projection reconciliation."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import TYPE_CHECKING

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ids import ProtectedRef, validate_opaque_id
from itera_lab_report.domain.values import JsonValue, canonical_sha256_hex, freeze_value

if TYPE_CHECKING:
    from itera_lab_report.domain.state import EvidenceRecord

_PLACEHOLDER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"jelaskan\s+langkah-langkah", re.IGNORECASE),
    re.compile(r"tuliskan\s+kesimpulan", re.IGNORECASE),
    re.compile(r"tuliskan\s+deskripsi", re.IGNORECASE),
    re.compile(r"\[tuliskan", re.IGNORECASE),
    re.compile(r"\[isi", re.IGNORECASE),
    re.compile(r"placeholder\s+text", re.IGNORECASE),
    re.compile(r"JUDUL\s+PRAKTIKUM"),
    re.compile(r"BULAN\s+PENGERJAAN"),
    re.compile(r"gambar\s+dokumentasi\s+belum\s+tersedia", re.IGNORECASE),
)

_BOLD_COLON_RE = re.compile(r"\*[^*\n]+:\*|\*[^*\n]+\*:")
_UNSAFE_TYPST_DIRECTIVE_RE = re.compile(
    r"(?:^|[\s;])#(?:import|include|read|eval|plugin|sys)\b", re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class TextRun:
    """Styled inline text segment inside Semantic IR."""

    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False


@dataclass(frozen=True, slots=True)
class ParagraphNode:
    """Semantic paragraph linked optionally to substantiated claim IDs."""

    node_id: str
    runs: tuple[TextRun, ...]
    claim_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class HeadingNode:
    """Explicit sub-heading inside a document section."""

    node_id: str
    level: int
    title: str


@dataclass(frozen=True, slots=True)
class ListItemNode:
    """Single item in a list with optional bold title (never followed by colon)."""

    title: str | None
    runs: tuple[TextRun, ...]


@dataclass(frozen=True, slots=True)
class ListNode:
    """Ordered or unordered list enforcing two-line item formatting."""

    node_id: str
    ordered: bool
    numbering: str
    items: tuple[ListItemNode, ...]


@dataclass(frozen=True, slots=True)
class TableNode:
    """Typed table with explicit millimeter widths bounded by template printable width."""

    node_id: str
    caption: str
    columns_mm: tuple[float, ...]
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


@dataclass(frozen=True, slots=True)
class FigureNode:
    """Typed figure referencing a staged CAS ProtectedRef and optional evidence ID."""

    node_id: str
    asset_ref: ProtectedRef
    caption: str
    alt_text: str
    width_pct: int = 100
    is_empirical_proof: bool = False
    evidence_id: str | None = None


@dataclass(frozen=True, slots=True)
class CodeBlockNode:
    """Source code or CLI transcript block."""

    node_id: str
    language: str
    source_ref: str
    code: str


@dataclass(frozen=True, slots=True)
class MathNode:
    """Validated mathematical expression node."""

    node_id: str
    expression: str
    block: bool = False


@dataclass(frozen=True, slots=True)
class CitationNode:
    """Public academic citation separate from private provenance."""

    node_id: str
    key: str
    citation_text: str


@dataclass(frozen=True, slots=True)
class ExtensionNode:
    """Constrained plugin-specific Semantic IR node."""

    node_id: str
    plugin_id: str
    extension_kind: str
    data: Mapping[str, JsonValue]

    def __post_init__(self) -> None:
        frozen = freeze_value(self.data)
        if not isinstance(frozen, Mapping):
            raise DomainError("VALIDATION_ERROR", "ExtensionNode.data must be a mapping")
        object.__setattr__(self, "data", frozen)


type IRContentNode = (
    ParagraphNode
    | HeadingNode
    | ListNode
    | TableNode
    | FigureNode
    | CodeBlockNode
    | MathNode
    | CitationNode
    | ExtensionNode
)


@dataclass(frozen=True, slots=True)
class SectionNode:
    """Top-level report section in canonical order."""

    node_id: str
    section_key: str
    heading: str
    children: tuple[IRContentNode, ...]


@dataclass(frozen=True, slots=True)
class DocumentMetadata:
    """Non-sensitive report display metadata; personal fields live in protected CAS."""

    report_id: str
    course_key: str
    module_number: str
    title: str
    cover_title: str
    inner_title: str
    date_label: str
    session: int
    student_protected_ref: ProtectedRef
    class_label: str
    assistants: tuple[str, ...]
    members: tuple[str, ...] = ()
    course_code: str = ""
    course_name: str = ""
    lecturer: str = ""


@dataclass(frozen=True, slots=True)
class SemanticDocument:
    """Canonical Semantic IR document root."""

    ir_version: str
    document_id: str
    revision: int
    template_pin: str
    metadata: DocumentMetadata
    sections: tuple[SectionNode, ...]


@dataclass(frozen=True, slots=True)
class TemplateLayer:
    """Single layer in composable template hierarchy."""

    layer_name: str
    version: str
    fields: Mapping[str, JsonValue]
    overridable_fields: frozenset[str]

    def __post_init__(self) -> None:
        frozen = freeze_value(self.fields)
        if not isinstance(frozen, Mapping):
            raise DomainError("VALIDATION_ERROR", "TemplateLayer.fields must be mapping")
        object.__setattr__(self, "fields", frozen)


@dataclass(frozen=True, slots=True)
class ComposedTemplate:
    """Resolved immutable template contract with cryptographic version pin."""

    template_id: str
    version: str
    paper_format: str  # "B5" | "A4"
    page_width_mm: float
    page_height_mm: float
    margin_top_pt: float
    margin_bottom_pt: float
    margin_left_pt: float
    margin_right_pt: float
    max_table_width_mm: float
    min_body_font_pt: float
    body_font_family: str
    line_leading_em: float
    paragraph_spacing_em: float
    required_sections: tuple[str, ...]
    composition_digest: str


def compose_template_config(
    *,
    template_id: str,
    version: str,
    institution_base: TemplateLayer,
    course_layer: TemplateLayer,
    module_layer: TemplateLayer | None = None,
    local_overrides: Mapping[str, JsonValue] | None = None,
) -> ComposedTemplate:
    """Compose template layers with explicit overridability & hard academic floor checks."""
    merged: dict[str, JsonValue] = dict(institution_base.fields)
    allowed_next = institution_base.overridable_fields

    layers = [course_layer]
    if module_layer is not None:
        layers.append(module_layer)

    for layer in layers:
        for k, v in layer.fields.items():
            if k in merged and k not in allowed_next:
                raise DomainError(
                    "POLICY_BLOCKER",
                    f"Template layer {layer.layer_name!r} attempted forbidden override of {k!r}",
                )
            merged[k] = v
        allowed_next = allowed_next | layer.overridable_fields

    if local_overrides:
        for k, v in local_overrides.items():
            if k not in allowed_next:
                raise DomainError(
                    "POLICY_BLOCKER",
                    f"Local override cannot alter locked template rule {k!r}",
                )
            merged[k] = v

    min_font = float(_num(merged, "min_body_font_pt"))
    if min_font < 12.0:
        raise DomainError(
            "POLICY_BLOCKER",
            f"Mandatory body font floor is 12.0pt, attempted {min_font}",
        )

    paper_format = _str(merged, "paper_format")
    max_table_mm = float(_num(merged, "max_table_width_mm"))
    if paper_format == "B5" and max_table_mm > 125.0:
        raise DomainError(
            "POLICY_BLOCKER",
            f"B5 template max_table_width_mm cannot exceed 125.0mm (got {max_table_mm})",
        )

    req_secs_raw = merged.get("required_sections", ())
    if not isinstance(req_secs_raw, tuple):
        raise DomainError("VALIDATION_ERROR", "required_sections must be a sequence")
    req_secs = tuple(str(s) for s in req_secs_raw)

    digest = canonical_sha256_hex(
        {
            "template_id": template_id,
            "version": version,
            "merged": merged,
        }
    )

    return ComposedTemplate(
        template_id=template_id,
        version=version,
        paper_format=paper_format,
        page_width_mm=float(_num(merged, "page_width_mm")),
        page_height_mm=float(_num(merged, "page_height_mm")),
        margin_top_pt=float(_num(merged, "margin_top_pt")),
        margin_bottom_pt=float(_num(merged, "margin_bottom_pt")),
        margin_left_pt=float(_num(merged, "margin_left_pt")),
        margin_right_pt=float(_num(merged, "margin_right_pt")),
        max_table_width_mm=max_table_mm,
        min_body_font_pt=min_font,
        body_font_family=_str(merged, "body_font_family"),
        line_leading_em=float(_num(merged, "line_leading_em")),
        paragraph_spacing_em=float(_num(merged, "paragraph_spacing_em")),
        required_sections=req_secs,
        composition_digest=digest,
    )


def _str(m: Mapping[str, JsonValue], k: str) -> str:
    val = m.get(k)
    if not isinstance(val, str):
        raise DomainError("VALIDATION_ERROR", f"Template field {k!r} must be str")
    return val


def _num(m: Mapping[str, JsonValue], k: str) -> float:
    val = m.get(k)
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise DomainError("VALIDATION_ERROR", f"Template field {k!r} must be numeric")
    return float(val)


def _check_text_safety(text: str, *, context: str, errors: list[str]) -> None:
    for pat in _PLACEHOLDER_PATTERNS:
        if pat.search(text):
            errors.append(f"Placeholder text detected in {context}: {pat.pattern}")
    if _BOLD_COLON_RE.search(text):
        errors.append(f"Forbidden bold-title colon detected in {context}")
    if _UNSAFE_TYPST_DIRECTIVE_RE.search(text):
        errors.append(f"Unsafe Typst directive syntax detected in {context}")


def validate_semantic_document(
    doc: SemanticDocument,
    template: ComposedTemplate,
    *,
    known_evidences: Mapping[str, EvidenceRecord] = MappingProxyType({}),
    known_claim_ids: frozenset[str] = frozenset(),
    registered_extensions: frozenset[tuple[str, str]] = frozenset(),
) -> tuple[str, ...]:
    """Validate Semantic IR structure, rules, extensions, references, and safety.

    Returns a tuple of violation descriptions; empty tuple means valid.
    """
    errors: list[str] = []
    seen_ids: set[str] = set()

    if doc.template_pin != template.composition_digest:
        errors.append(
            f"Template pin mismatch: document pins {doc.template_pin!r}, "
            f"active template is {template.composition_digest!r}"
        )

    _check_text_safety(doc.metadata.title, context="metadata.title", errors=errors)
    _check_text_safety(doc.metadata.cover_title, context="metadata.cover_title", errors=errors)
    _check_text_safety(doc.metadata.inner_title, context="metadata.inner_title", errors=errors)

    present_sections: set[str] = set()
    for sec in doc.sections:
        if sec.node_id in seen_ids:
            errors.append(f"Duplicate node_id {sec.node_id!r}")
        seen_ids.add(sec.node_id)
        present_sections.add(sec.section_key)
        _check_text_safety(sec.heading, context=f"section:{sec.node_id}", errors=errors)
        if not sec.children:
            errors.append(f"Section {sec.section_key!r} ({sec.node_id}) is empty")

        for child in sec.children:
            if child.node_id in seen_ids:
                errors.append(f"Duplicate node_id {child.node_id!r}")
            seen_ids.add(child.node_id)
            _validate_ir_child(
                child,
                template=template,
                known_evidences=known_evidences,
                known_claim_ids=known_claim_ids,
                registered_extensions=registered_extensions,
                errors=errors,
            )

    for req_sec in template.required_sections:
        if req_sec not in present_sections:
            errors.append(f"Required template section {req_sec!r} is missing")

    return tuple(errors)


def _validate_ir_child(
    node: IRContentNode,
    *,
    template: ComposedTemplate,
    known_evidences: Mapping[str, EvidenceRecord],
    known_claim_ids: frozenset[str],
    registered_extensions: frozenset[tuple[str, str]],
    errors: list[str],
) -> None:
    if isinstance(node, ParagraphNode):
        for run in node.runs:
            _check_text_safety(run.text, context=f"paragraph:{node.node_id}", errors=errors)
        for cid in node.claim_ids:
            if known_claim_ids and cid not in known_claim_ids:
                errors.append(f"Paragraph {node.node_id!r} references unknown claim {cid!r}")
    elif isinstance(node, HeadingNode):
        _check_text_safety(node.title, context=f"heading:{node.node_id}", errors=errors)
    elif isinstance(node, ListNode):
        for idx, item in enumerate(node.items):
            if item.title is not None:
                if item.title.rstrip().endswith(":"):
                    errors.append(
                        f"List item {node.node_id}[{idx}] bold title {item.title!r} "
                        "must not end with colon ':'"
                    )
                _check_text_safety(
                    item.title, context=f"list:{node.node_id}[{idx}].title", errors=errors
                )
            for run in item.runs:
                _check_text_safety(run.text, context=f"list:{node.node_id}[{idx}]", errors=errors)
    elif isinstance(node, TableNode):
        if len(node.columns_mm) < 2:
            errors.append(f"Table {node.node_id!r} must have at least 2 columns")
        if len(node.headers) != len(node.columns_mm):
            errors.append(f"Table {node.node_id!r} header count != column count")
        total_w = sum(node.columns_mm)
        if total_w > template.max_table_width_mm:
            errors.append(
                f"Table {node.node_id!r} width {total_w:.2f}mm exceeds template limit "
                f"{template.max_table_width_mm:.2f}mm"
            )
        for r_idx, row in enumerate(node.rows):
            if len(row) != len(node.columns_mm):
                errors.append(f"Table {node.node_id!r} row {r_idx} width mismatch")
            for cell in row:
                _check_text_safety(cell, context=f"table:{node.node_id}", errors=errors)
    elif isinstance(node, FigureNode):
        _check_text_safety(node.caption, context=f"figure:{node.node_id}", errors=errors)
        if node.width_pct < 10 or node.width_pct > 100:
            errors.append(f"Figure {node.node_id!r} width_pct must be in [10, 100]")
        if node.is_empirical_proof:
            if node.evidence_id is None:
                errors.append(f"Empirical figure {node.node_id!r} must link an evidence_id")
            elif known_evidences:
                ev = known_evidences.get(node.evidence_id)
                if ev is None:
                    errors.append(
                        f"Figure {node.node_id!r} references missing evidence {node.evidence_id!r}"
                    )
                elif ev.capture_origin in ("instruction_pdf", "unrelated_report"):
                    errors.append(
                        f"Figure {node.node_id!r} uses invalid proof origin {ev.capture_origin!r}"
                    )
    elif isinstance(node, CodeBlockNode):
        if not node.code.strip():
            errors.append(f"CodeBlock {node.node_id!r} cannot be empty")
    elif isinstance(node, MathNode):
        _check_text_safety(node.expression, context=f"math:{node.node_id}", errors=errors)
    elif isinstance(node, CitationNode):
        _check_text_safety(node.citation_text, context=f"citation:{node.node_id}", errors=errors)
    elif (node.plugin_id, node.extension_kind) not in registered_extensions:
        errors.append(
            f"Unsupported extension node ({node.plugin_id!r}, {node.extension_kind!r}) "
            f"at {node.node_id!r}"
        )


def export_editable_projection(doc: SemanticDocument) -> str:
    """Export revision-tagged editable Markdown projection preserving stable node IDs."""
    lines = [
        f"<!-- itera-lab-report:document_id={doc.document_id} base_revision={doc.revision} "
        f"template_pin={doc.template_pin} -->",
        f"# {doc.metadata.title}",
        "",
    ]
    for sec in doc.sections:
        lines.append(f"<!-- itera-lab-report:section={sec.node_id} key={sec.section_key} -->")
        lines.append(f"## {sec.heading}")
        lines.append("")
        for child in sec.children:
            if isinstance(child, ParagraphNode):
                text = "".join(r.text for r in child.runs)
                lines.append(f"<!-- itera-lab-report:node={child.node_id} kind=paragraph -->")
                lines.append(text)
                lines.append("")
            elif isinstance(child, HeadingNode):
                lines.append(f"<!-- itera-lab-report:node={child.node_id} kind=heading -->")
                lines.append(f"{'#' * min(6, max(3, child.level + 1))} {child.title}")
                lines.append("")
    return "\n".join(lines)


_HEADER_META_RE = re.compile(
    r"^<!--\s*itera-lab-report:document_id=(\S+)\s+base_revision=(\d+)\s+template_pin=(\S+)\s*-->$"
)
_NODE_MARKER_RE = re.compile(r"^<!--\s*itera-lab-report:node=(\S+)\s+kind=(\S+)\s*-->$")


def import_candidate_projection(
    current_doc: SemanticDocument,
    candidate_markdown: str,
) -> SemanticDocument:
    """Reconcile direct candidate projection edits against recorded base_revision.

    Rejects stale base revisions, unknown node IDs, or unsafe directives atomically.
    """
    raw_lines = candidate_markdown.splitlines()
    if not raw_lines:
        raise DomainError("VALIDATION_ERROR", "Candidate projection is empty")
    hdr = _HEADER_META_RE.match(raw_lines[0].strip())
    if hdr is None:
        raise DomainError(
            "VALIDATION_ERROR", "Missing itera-lab-report base_revision header in projection"
        )

    doc_id, base_rev_str, tpl_pin = hdr.group(1), hdr.group(2), hdr.group(3)
    if doc_id != current_doc.document_id:
        raise DomainError("VALIDATION_ERROR", f"Document ID mismatch: {doc_id!r}")
    if int(base_rev_str) != current_doc.revision:
        raise DomainError(
            "REVISION_CONFLICT",
            f"Stale workspace projection base_revision={base_rev_str}, "
            f"canonical revision is {current_doc.revision}",
        )
    if tpl_pin != current_doc.template_pin:
        raise DomainError("REVISION_CONFLICT", "Template pin changed since projection export")

    # Parse updated paragraph texts keyed by stable node_id
    updates: dict[str, str] = {}
    i = 1
    while i < len(raw_lines):
        m = _NODE_MARKER_RE.match(raw_lines[i].strip())
        if m is not None:
            nid, kind = m.group(1), m.group(2)
            validate_opaque_id(nid, field_name="node_id")
            if nid in updates:
                raise DomainError("VALIDATION_ERROR", f"Ambiguous duplicate node marker {nid!r}")
            body_lines: list[str] = []
            j = i + 1
            while j < len(raw_lines) and not raw_lines[j].strip().startswith(
                "<!-- itera-lab-report:"
            ):
                body_lines.append(raw_lines[j])
                j += 1
            if kind == "paragraph":
                updates[nid] = "\n".join(body_lines).strip()
            i = j
        else:
            i += 1

    known_para_ids = {
        c.node_id
        for sec in current_doc.sections
        for c in sec.children
        if isinstance(c, ParagraphNode)
    }
    unknown = set(updates.keys()) - known_para_ids
    if unknown:
        raise DomainError(
            "VALIDATION_ERROR",
            f"Candidate projection references unknown/non-paragraph nodes: {sorted(unknown)}",
        )

    new_sections: list[SectionNode] = []
    for sec in current_doc.sections:
        new_children: list[IRContentNode] = []
        for child in sec.children:
            if isinstance(child, ParagraphNode) and child.node_id in updates:
                new_text = updates[child.node_id]
                errs: list[str] = []
                _check_text_safety(new_text, context=f"import:{child.node_id}", errors=errs)
                if errs:
                    raise DomainError("POLICY_BLOCKER", "; ".join(errs))
                new_children.append(replace(child, runs=(TextRun(text=new_text),)))
            else:
                new_children.append(child)
        new_sections.append(replace(sec, children=tuple(new_children)))

    return replace(
        current_doc,
        revision=current_doc.revision + 1,
        sections=tuple(new_sections),
    )


def semantic_doc_to_canonical_json(doc: SemanticDocument) -> str:
    """Serialize key SemanticDocument content deterministically for CAS storage."""
    payload = {
        "ir_version": doc.ir_version,
        "document_id": doc.document_id,
        "revision": doc.revision,
        "template_pin": doc.template_pin,
        "sections": [
            {
                "node_id": s.node_id,
                "section_key": s.section_key,
                "heading": s.heading,
                "children_count": len(s.children),
            }
            for s in doc.sections
        ],
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=False)
