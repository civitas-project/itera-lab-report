# Architecture Diagrams Pipeline

PlantUML source diagrams in `docs/diagrams/*.puml` compile deterministically to vector SVG assets under `docs/diagrams/rendered/*.svg`.

## Inventory

- `architecture_overview.puml` (`rendered/architecture_overview.svg`): Hexagonal package layer dependencies matching `[tool.importlinter.contracts]` in [pyproject.toml](../../pyproject.toml).
- `authority_worker_bce.puml` (`rendered/authority_worker_bce.svg`): Boundary-Control-Entity sequence covering command admission, SQLite `BEGIN IMMEDIATE` persistence, fenced worker leases, isolated `bubblewrap`/Typst execution, and independent verification.

## Asset Rules

- Commit only vector `.svg` outputs under `docs/diagrams/rendered/`.
- Do not add raster images (`.png`, `.jpg`, `.webp`) under `docs/diagrams/rendered/`.
