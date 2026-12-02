# Architecture Diagrams Pipeline

PlantUML source diagrams in `docs/diagrams/*.puml` compile deterministically to vector SVG assets in `docs/diagrams/rendered/*.svg` through ASEP (`render_diagrams` / `asep render`).

## Inventory

- `laprak_architecture_overview.puml` (`rendered/laprak_architecture_overview.svg`)<br>
  Hexagonal layer dependencies matching `[tool.importlinter.contracts]` in `pyproject.toml`.
- `laprak_authority_worker_bce.puml` (`rendered/laprak_authority_worker_bce.svg`)<br>
  Boundary-Control-Entity sequence diagram covering command admission, SQLite `BEGIN IMMEDIATE` persistence, fenced worker leases, isolated bubblewrap/Typst execution, and independent verification.

## Rules

- Commit only vector `.svg` files under `docs/diagrams/rendered/`.
- Do not store raster images (`.png`, `.jpg`, `.webp`) in `docs/diagrams/rendered/`.
