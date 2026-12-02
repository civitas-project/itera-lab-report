# Visual Design System

Design tokens and presentation rules for the `itera-lab-report` Textual operator console, Sphinx documentation, and architecture diagrams. Institutional report layouts (`b5.typ` and `a4.typ`) follow ITERA template geometry and are checked by `PdfSvgDocumentVerifier`.

## Visual Direction

`itera-lab-report` uses a calm, high-contrast terminal identity paired with clean light-mode documentation assets.

- Surface geometry keeps flat rectangular borders with zero gradients, drop-shadow glow, or rounded pill chrome.
- Console layout maintains a steady three-part hierarchy (top telemetry bar, tabbed tables, docked status banner) that reflows into stacked panels below 76 terminal columns.
- Motion stays disabled except explicit focus indicators (`#58A6FF` in dark mode, `#0969DA` in light mode) and the instant theme toggle (`t`).

## Palette

| Role | Dark Mode (Default) | Light Mode (`t` toggle) | Design Purpose |
| :--- | :--- | :--- | :--- |
| Canvas / Background | `#0D1117` | `#F6F8FA` | Neutral terminal canvas with a bright reversible light option |
| Elevated Surface | `#161B22` | `#FFFFFF` | Separates header telemetry and alert banners from data tables |
| Primary Text | `#F0F6FC` | `#1F2328` | Exceeds `14:1` contrast on both canvases and elevated surfaces |
| Secondary Text | `#C9D1D9` | `#424A53` | Empty states and diagram annotations (`>= 8:1` contrast) |
| Component Border | `#7D8590` | `#57606A` | Visible table and panel borders meeting WCAG `3.0:1` non-text contrast |
| Brand Navy | `#1E3A5F` | `#1E3A5F` | Shared structural anchor for SVG diagrams and HTML headings |
| Focus / Action Accent | `#58A6FF` / `#0B5394` fill | `#0969DA` / `#0550AE` fill | Reserved for keyboard focus rings, primary buttons, and diagram flow arrows |
| Warning / Error Banner | `#F2CC60` on `#2D2208` / `#FFDCD7` on `#3B1219` | `#4D2D00` on `#FFF8C5` / `#82071E` on `#FFEBE9` | Banner states paired with `[STALE WATERMARK]` or `[ERROR]` text labels |

## Typography and Rendering Surfaces

### Textual Console (`IteraLabReportOperatorApp`)

Inherits the host terminal monospace grid so hexadecimal SHA-256 digests, revision counters, and gate status columns align cleanly without decorative chrome.

### Architecture and UML Diagrams

Renders vector SVGs with `Liberation Sans, sans-serif` on `#FFFFFF` and `#F8FAFC` backgrounds (`docs/diagrams/rendered/*.svg`) so diagrams integrate cleanly into light documentation pages.

### Sphinx HTML Documentation

Overrides default Alabaster muted grays via `docs/_static/custom.css`, using `#4A5568` (`7.53:1`) for secondary captions and `#1E3A5F` (`11.50:1`) for headings and links on `#FFFFFF`.
