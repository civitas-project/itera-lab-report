"""Offline deterministic UML-to-SVG diagram renderer with directive safety checks."""

from __future__ import annotations

import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

import defusedxml.ElementTree as Det

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.values import canonical_sha256_hex

_UNSAFE_PUML_RE = re.compile(r"!(?:include|import|pragma\s+graphviz_dot|stdlib)\b", re.IGNORECASE)
_CLASS_HEADER_RE = re.compile(
    r"^\s*(?:(abstract)\s+)?(class|interface|enum)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\{)?\s*$"
)
_RELATION_RE = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s+(<\|\.\.|<\||--\||\.+>|<--|-->|--\*|--o|\.\.>|o--|\*--)\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)(?:\s*:\s*(.+))?\s*$"
)


@dataclass(frozen=True, slots=True)
class UmlDiagramResult:
    """Validated vector SVG output produced deterministically offline."""

    svg_bytes: bytes
    svg_sha256: str
    renderer_mode: str
    class_count: int
    relation_count: int


@dataclass(slots=True)
class _UmlClassBox:
    name: str
    kind: str
    abstract: bool
    members: list[str]


class PlantUmlSvgAdapter:
    """Renders safe subset of PlantUML class/interface syntax deterministically to SVG."""

    def render_svg(self, puml_source: str) -> UmlDiagramResult:
        """Parse safe PlantUML text into verified offline W3C vector SVG without network calls."""
        if _UNSAFE_PUML_RE.search(puml_source):
            raise DomainError(
                "SECURITY_ERROR",
                "Unsafe PlantUML filesystem/include directive rejected",
            )
        lines = [ln.strip() for ln in puml_source.splitlines() if ln.strip()]
        if not any(ln.startswith("@startuml") for ln in lines) or not any(
            ln.startswith("@enduml") for ln in lines
        ):
            raise DomainError(
                "VALIDATION_ERROR",
                "PlantUML source must contain @startuml and @enduml markers",
            )

        classes: dict[str, _UmlClassBox] = {}
        relations: list[tuple[str, str, str, str]] = []
        current_box: _UmlClassBox | None = None

        for line in lines:
            if line.startswith(("@startuml", "@enduml", "'", "skinparam", "hide ", "title ")):
                continue
            if line == "}":
                current_box = None
                continue
            if current_box is not None:
                current_box.members.append(line)
                continue
            hdr = _CLASS_HEADER_RE.match(line)
            if hdr is not None:
                is_abs = hdr.group(1) is not None
                kind = hdr.group(2)
                cname = hdr.group(3)
                box = classes.setdefault(
                    cname,
                    _UmlClassBox(name=cname, kind=kind, abstract=is_abs, members=[]),
                )
                if line.endswith("{"):
                    current_box = box
                continue
            rel = _RELATION_RE.match(line)
            if rel is not None:
                lhs, op, rhs, label = (
                    rel.group(1),
                    rel.group(2),
                    rel.group(3),
                    (rel.group(4) or ""),
                )
                classes.setdefault(
                    lhs, _UmlClassBox(name=lhs, kind="class", abstract=False, members=[])
                )
                classes.setdefault(
                    rhs, _UmlClassBox(name=rhs, kind="class", abstract=False, members=[])
                )
                relations.append((lhs, op, rhs, label.strip()))

        if not classes:
            raise DomainError("VALIDATION_ERROR", "PlantUML source declared zero UML classes/types")

        svg_bytes = _build_vector_svg(list(classes.values()), relations)
        # Independently verify resulting SVG parses cleanly with defusedxml
        Det.fromstring(svg_bytes)
        return UmlDiagramResult(
            svg_bytes=svg_bytes,
            svg_sha256=canonical_sha256_hex({"svg": svg_bytes.decode("utf-8")}),
            renderer_mode="offline_native_vector_svg",
            class_count=len(classes),
            relation_count=len(relations),
        )


def _build_vector_svg(
    boxes: list[_UmlClassBox],
    relations: list[tuple[str, str, str, str]],
) -> bytes:
    box_w = 220
    pad_x = 40
    pad_y = 30
    gap_x = 60
    cols = max(1, min(3, len(boxes)))

    coords: dict[str, tuple[int, int, int, int]] = {}
    max_bottom = 140
    for idx, box in enumerate(boxes):
        col = idx % cols
        row = idx // cols
        x = pad_x + col * (box_w + gap_x)
        y = pad_y + row * 180
        box_h = max(72, 42 + len(box.members) * 18)
        coords[box.name] = (x, y, box_w, box_h)
        max_bottom = max(max_bottom, y + box_h + pad_y)

    total_w = pad_x * 2 + cols * box_w + max(0, cols - 1) * gap_x
    total_h = max_bottom + 40

    elems: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{total_h}" '
            f'viewBox="0 0 {total_w} {total_h}">'
        ),
        '<rect x="0" y="0" width="100%" height="100%" fill="#FFFFFF"/>',
    ]

    for lhs, op, rhs, label in relations:
        x1, y1, w1, h1 = coords[lhs]
        x2, y2, w2, h2 = coords[rhs]
        cx1, cy1 = x1 + w1 // 2, y1 + h1 // 2
        cx2, cy2 = x2 + w2 // 2, y2 + h2 // 2
        dash = ' stroke-dasharray="6 4"' if "." in op else ""
        elems.append(
            f'<line x1="{cx1}" y1="{cy1}" x2="{cx2}" y2="{cy2}" '
            f'stroke="#1F2937" stroke-width="1.5"{dash}/>'
        )
        if label:
            mx, my = (cx1 + cx2) // 2, (cy1 + cy2) // 2 - 4
            elems.append(
                f'<text x="{mx}" y="{my}" font-family="Liberation Sans, sans-serif" '
                f'font-size="11" fill="#374151" text-anchor="middle">{escape(label)}</text>'
            )

    for box in boxes:
        x, y, w, h = coords[box.name]
        elems.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" '
            'fill="#F8FAFC" stroke="#1E3A5F" stroke-width="1.5"/>'
        )
        elems.append(f'<rect x="{x}" y="{y}" width="{w}" height="28" rx="4" fill="#1E3A5F"/>')
        stereo = (
            f"<<{box.kind}>> " if box.kind != "class" else ("<<abstract>> " if box.abstract else "")
        )
        title = escape(f"{stereo}{box.name}")
        elems.append(
            f'<text x="{x + w // 2}" y="{y + 18}" font-family="Liberation Sans, sans-serif" '
            f'font-size="12" font-weight="bold" fill="#FFFFFF" text-anchor="middle">{title}</text>'
        )
        for m_idx, member in enumerate(box.members):
            my = y + 46 + m_idx * 17
            elems.append(
                f'<text x="{x + 10}" y="{my}" font-family="Liberation Mono, monospace" '
                f'font-size="10" fill="#111827">{escape(member)}</text>'
            )

    elems.append("</svg>")
    return "\n".join(elems).encode("utf-8")
