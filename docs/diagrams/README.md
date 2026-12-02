# Architecture Diagrams Pipeline

PlantUML source diagrams in `docs/diagrams/*.puml` compile deterministically to vector SVG assets in `docs/diagrams/rendered/*.svg` through ASEP (`render_diagrams` / `asep render`).

## Inventory

- `architecture_overview.puml` (`rendered/architecture_overview.svg`): Hexagonal layer dependencies matching `[tool.importlinter.contracts]` in `pyproject.toml`.
- `authority_worker_bce.puml` (`rendered/authority_worker_bce.svg`): Boundary-Control-Entity sequence diagram covering command admission, SQLite `BEGIN IMMEDIATE` persistence, fenced worker leases, isolated bubblewrap/Typst execution, and independent verification.

## Rules

- Commit only vector `.svg` files under `docs/diagrams/rendered/`.
- Do not store raster images (`.png`, `.jpg`, `.webp`) in `docs/diagrams/rendered/`.
