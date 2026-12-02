# Changelog

This changelog tracks notable releases and verified capabilities of `itera-lab-report` in Keep a Changelog v1.1.0 format.

---

<!-- @gov:GOV-RELEASE -->
## [0.1.0a1] - 2026-12-02 (Initial release)

### Added

- Implemented immutable domain models (`Workspace -> Semester -> CourseInstance -> Report`), acyclic task DAG invalidation (`dag.py`), deterministic knowledge/grounding evaluators, strict `SemanticDocument` IR (`ir.py`), event reducers, and multi-hop schema upcasters (`UpcasterRegistry`) backed by single-writer `BEGIN IMMEDIATE` `SQLiteEventStore` (`ADR-0001`, `ADR-0004`).
- Implemented `CasProtectedStore` with domain partitions (`public`, `workspace`, `sensitive`, `restricted`), blob-before-reference staging, corruption quarantine, pin-aware garbage collection, and atomic `create_consistent_backup` / `restore_backup_with_erasure_barrier` (`ADR-0002`).
- Implemented HTTP/ASGI Authority transport (`FastAPI` + `Uvicorn`), bearer authentication, non-loopback TLS fail-closed enforcement, durable `OperationIntent`, monotonic lease fencing, `outcome_unknown` reconciliation, `PluginRegistry`, and fail-closed `BubblewrapSandboxRunner` (`ADR-0003`).
- Implemented page-linked PDF extraction (`pdfplumber` + `pypdfium2` + optional `pytesseract` OCR coverage diagnostics), offline vector PlantUML-to-SVG rendering (`PlantUmlSvgAdapter`), `TypstRendererAdapter` (`--root` confined), independent `PdfSvgDocumentVerifier` (SVG `viewBox`, page-1 cover anchors, font checks, margin bounds, `[REAL DATA]` placeholder enforcement), and `DeterministicZipPackager`.
- Implemented built-in course plugins for `computer-networks` (B5, `ipaddress` VLSM & OSPF wildcard validation), `database` (B5, static SQL validation & `bwrap` SQLite execution), and `object-oriented-programming` (A4, `bwrap` `javac`/`java` runner, offline UML SVG, root `.java` ZIP bundling), alongside parameterized `b5.typ` & `a4.typ` templates.
- Shipped unified Typer CLI (`itera-lab-report`), accessible Textual Operator Console (`IteraLabReportOperatorApp` with dark/light toggle, responsive compact reflow, row-targeted approve/alt actions, and explicit loading/error states), official MCP server (`mcp stdio`/`http`), typed SDK (`IteraLabReportClient`), optional `pydantic-ai-slim` adapter, `G0`-`G6` verification gates, `DESIGN.md`, accessible Sphinx Alabaster overrides, and light-palette PlantUML architecture SVG diagrams.

### Verified Baseline (`linux-x86_64`)

- Full local quality gate suite passes across `uv lock --check`, `ruff`, `basedpyright`, `lint-imports`, `pytest`, `sphinx-build -W -n`, `pip-audit`, `asep check`, and `uv build`.

### Known Open Blockers

- Non-`linux-x86_64` targets (`linux-aarch64`, `macos-x86_64`, `macos-arm64`, `windows-x86_64`) remain `BLOCKED` pending native runners (`BLK-PLATFORM-MATRIX`).
- Official course module PDFs/rubrics (`BLK-SOURCE-*`), proprietary font/logo redistribution (`BLK-ASSETS-*`), host `tesseract` binary (`BLK-OCR-TESSERACT`), SecretService keyring (`BLK-KEYRING-HEADLESS`), and external DBMS/Packet Tracer automation (`BLK-TOOLS-EXTERNAL`) remain explicitly documented as blockers.
