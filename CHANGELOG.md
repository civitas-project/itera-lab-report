# Changelog

All notable changes to `laprak` (`itera-lab-report`) are recorded in this file in Keep a Changelog v1.1.0 format.

---

<!-- @gov:GOV-RELEASE -->
## [0.1.0a1] - 2026-12-02 (Initial release)

### Added

- **Pure Domain Core & Event-Sourced Authority (`ADR-0001`, `ADR-0004`)**<br>
  Implemented immutable domain models (`Workspace -> Semester -> CourseInstance -> Report`), acyclic task DAG invalidation (`dag.py`), deterministic knowledge/grounding evaluators, strict `SemanticDocument` IR (`ir.py`), event reducers, and multi-hop schema upcasters (`UpcasterRegistry`) backed by single-writer `BEGIN IMMEDIATE` `SQLiteEventStore`.
- **Content-Addressed Storage & Recovery Barriers (`ADR-0002`)**<br>
  Implemented `CasProtectedStore` with domain partitions (`public`, `workspace`, `sensitive`, `restricted`), blob-before-reference staging, corruption quarantine, pin-aware garbage collection, and atomic `create_consistent_backup` / `restore_backup_with_erasure_barrier`.
- **Stateless Worker & Linux Bubblewrap Sandbox (`ADR-0003`)**<br>
  Implemented HTTP/ASGI Authority transport (`FastAPI` + `Uvicorn`), bearer authentication, non-loopback TLS fail-closed enforcement, durable `OperationIntent` + monotonic lease fencing + `outcome_unknown` reconciliation, `PluginRegistry`, and fail-closed `BubblewrapSandboxRunner`.
- **Document Ingestion, Rendering & Verification Pipeline**<br>
  Implemented page-linked PDF extraction (`pdfplumber` + `pypdfium2` + optional `pytesseract` OCR coverage diagnostics), offline vector PlantUML-to-SVG rendering (`PlantUmlSvgAdapter`), `TypstRendererAdapter` (`--root` confined), independent `PdfSvgDocumentVerifier` (SVG `viewBox`, page-1 cover anchors, font checks, margin bounds, banned placeholders), and `DeterministicZipPackager`.
- **Course Plugin Candidates & Parameterized Typst Templates**<br>
  Implemented built-in plugins for `computer-networks` (B5, `ipaddress` VLSM & OSPF wildcard validation), `database` (B5, static SQL validation & `bwrap` SQLite execution), and `object-oriented-programming` (A4, `bwrap` `javac`/`java` proof runner, offline UML SVG, root `.java` ZIP bundling), alongside fixed `b5.typ` & `a4.typ` templates (banner `bounds` vertical symmetry, proportional `0.90em` inline monospace, centered 18pt Garamond headings, and non-justified table typography).
- **Unified Interfaces & Governance Gates**<br>
  Shipped Typer resource/composite CLI (`laprak`), Textual Operator Console (`tui`), official MCP SDK server (`mcp stdio`/`http`), typed SDK (`LaprakClient`), optional `pydantic-ai-slim` adapter, `G0`-`G6` verification gates, structured logging/OpenTelemetry correlation, and Sphinx/ASEP repository documentation (`README.md`, `ARCHITECTURE.md`, `MANUAL.md`, `CONTRIBUTING.md`, `SECURITY.md`, ADRs, PlantUML SVG diagrams, CycloneDX SBOM).

### Verified Baseline (`linux-x86_64`)

- Full verification suite passing (`uv lock --check`, `ruff check`, `ruff format --check`, `basedpyright` 0 errors, `lint-imports` 4/4 contracts kept, `pytest` 50/50 tests passing, `sphinx-build -W -n` 0 warnings, `pip-audit` 0 vulnerabilities, `asep check` 0 violations, `uv build` wheel & sdist).

### Known Open Blockers

- Non-`linux-x86_64` targets (`linux-aarch64`, `macos-x86_64`, `macos-arm64`, `windows-x86_64`) remain `BLOCKED` pending native runners (`BLK-PLATFORM-MATRIX`).
- Official course module PDFs/rubrics (`BLK-SOURCE-*`), proprietary font/logo redistribution (`BLK-ASSETS-*`), host `tesseract` binary (`BLK-OCR-TESSERACT`), SecretService keyring (`BLK-KEYRING-HEADLESS`), and external DBMS/Packet Tracer automation (`BLK-TOOLS-EXTERNAL`) remain explicitly documented as blockers.
