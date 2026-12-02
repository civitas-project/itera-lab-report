# DESIGN.md

Product identity and visual system for `itera-lab-report` interactive terminal UI, Sphinx documentation, and architecture diagrams.
Academic Typst PDF geometry (`b5.typ`, `a4.typ`) remains governed by institutional `Template-Laprak` specifications and `PdfSvgDocumentVerifier`.

## Direction & Dials

- **Identity:** ITERA Informatics Engineering terminal-first lab report utility.
- **Dial:** `ENERGY 1 / RHYTHM 2 / MOTION 1`
  - **ENERGY 1 (Calm):** high-contrast neutral surfaces, sharp rectangular boundaries, zero decorative glow, gradients, or rounded pill chrome.
  - **RHYTHM 2 (Balanced):** distinct hierarchy across top telemetry bar, tabbed main tables, and docked status banner, reflowing into stacked actions below 76 terminal columns.
  - **MOTION 1 (Focus only):** static state transitions except explicit focus highlight (`#58A6FF` / `#0969DA`) and instant light/dark mode switch (`t`).

## Palette (R-29 Compliant: 2 Core Colors + 1 Accent + Neutrals)

| Role | Dark Mode (Default) | Light Mode (`t` toggle) | Written Purpose (`R-31`) |
|---|---|---|---|
| Canvas / Background | `#0D1117` | `#F6F8FA` | Neutral dark terminal default (`R-21`) with reversible bright studio canvas |
| Elevated Surface | `#161B22` | `#FFFFFF` | Separates summary telemetry and banners from main working tables |
| Primary Text | `#F0F6FC` | `#1F2328` | Exceeds `14:1` AA/AAA legibility over both canvases and elevated panels |
| Secondary / Muted Text | `#C9D1D9` | `#424A53` | Empty-state instructions and diagram edge labels (`>= 8:1` contrast) |
| Component Border | `#7D8590` | `#57606A` | Clear table, button, and panel outlines exceeding WCAG 1.4.11 `3.0:1` |
| Core Ink (Navy Brand) | `#1E3A5F` | `#1E3A5F` | Unifies documentation UML SVGs, PlantUML architecture boxes, and HTML headings |
| Focus / Primary Accent | `#58A6FF` / `#0B5394` fill | `#0969DA` / `#0550AE` fill | Single deliberate accent (`R-01`) reserved for keyboard `:focus` rings, primary CTA, and diagram arrows |
| Semantic Stale / Error | `#F2CC60` on `#2D2208` / `#FFDCD7` on `#3B1219` | `#4D2D00` on `#FFF8C5` / `#82071E` on `#FFEBE9` | High-contrast banner states always paired with explicit `[STALE WATERMARK]` or `[ERROR]` labels |

## Typography & Structural Reasons (`R-06`, `R-31`)

- **Textual TUI:** inherits host terminal monospace grid for aligned hexadecimal digests, watermark integers, and revision tables without custom terminal chrome.
- **Architecture & UML SVGs:** uses `Liberation Sans, sans-serif` on `#FFFFFF` / `#F8FAFC` surfaces so embedded documentation diagrams avoid dark-on-light contrast jarring and avoid monospace-as-heading styling.
- **Sphinx Alabaster Docs:** overrides stock footer (`#888`) and link accents via `docs/_static/custom.css` using `#4A5568` (`7.53:1`) and `#1E3A5F` (`11.50:1`) on `#FFFFFF`.
