# LAPRAK Implementation State & Handoff Index

**Current Milestone:** M7 Complete (Release `0.1.0a1` verified on `linux-x86_64`; non-`linux-x86_64` platforms & live external course sources remain explicitly `BLOCKED`)  
**Active Branch:** `main` (`Initial release` consolidated from verified M0-M7 deliverables and shared B5/A4 template conformance fixes)  
**Target Profile:** `linux-x86_64` (Void Linux `6.18.62_1`, CPython `3.14.8`, Typst `0.15.1`, bubblewrap `0.13.1`, OpenJDK/OpenJ9 `21.0.13.0.3`, offline vector UML SVG)  
**Normative Specification:** `LAPRAK_BLUEPRINT.md`  
**Execution Directive:** `GEMINI_4_HYDROGEN_IMPLEMENTATION.md`  
**Last Verified Gate (`WK-M7-01` + B5 Conformance Update):** `uv lock --check`, `ruff` (0 errors), `basedpyright` (0 errors), `lint-imports` (4 kept, 0 broken), `sphinx-build -W -n` (0 warnings), `pytest` (50/50 passed), `pip-audit` (0 known vulnerabilities), `asep_check` (0 docstring contract violations), CycloneDX SBOM (`docs/assurance/sbom.cdx.json`), clean-venv wheel/sdist & PyInstaller `--onefile` ELF smoke passed, `[tool.mutmut]` domain spot-check (`dag.py` + `scopes.py`: 144 killed / 92 survived of 236 mutants).

## Compact Blueprint Working Index

- **§1 Scope:** Private ITERA Informatics tool, terminal-only, 3 course candidates (`computer-networks`, `database`, `object-oriented-programming`), Typst-first, single Python package (`laprak`), 2 distributed roles (`authority`, `worker`), CPython 3.14.x.
- **§4 Architecture:** Pure `domain` -> `ports`/`contracts` -> `application`/`governance`/`verification` -> `adapters`/`infrastructure` -> `interfaces/{cli,tui,mcp,sdk}` & `services/{authority,worker}` -> `plugins` & `resources`.
- **§5 State & Persistence:** SQLite event store (`BEGIN IMMEDIATE`), opaque IDs, `ProtectedRef` separated sensitive payloads, CAS blob-before-reference + staged pins, DAG cycle rejection & typed invalidation, durable operation intent + attempt/lease/fence, `outcome_unknown` reconciliation.
- **§6 Pipeline:** Page-linked PDF ingestion (`pdfplumber` + `pypdfium2`, OCR fallback), Semantic IR, composable templates, Typst isolated build + rendered SVG/geometry check (`<= 0.5pt` anchors), canonical ZIP packaging.
- **§7 Interfaces:** Resource + composite CLI (`laprak`), Textual TUI, official MCP stdio/TLS remote, typed SDK, optional `pydantic-ai-slim` adapter; identical authority validation across all.
- **§8-9 Governance & Ops:** Gates G0-G6, fail-closed policy/isolation, backup/restore barrier, schema upcasters, measured performance budgets, private distribution.

## Unresolved External Blockers

- `BLK-SOURCE-CN`, `BLK-SOURCE-DB`, `BLK-SOURCE-OOP` (missing real module PDFs & official policies)
- `BLK-ASSETS-FONTS`, `BLK-ASSETS-LOGOS` (unlicensed proprietary fonts/logos excluded from package)
- `BLK-PLATFORM-MATRIX` (only `linux-x86_64` runner available)
- `BLK-OCR-TESSERACT` (`tesseract` binary not installed on host)
- `BLK-KEYRING-HEADLESS` (`fail.Keyring` in headless Linux session)
- `BLK-TOOLS-EXTERNAL` (`gitleaks`, Cisco Packet Tracer, live DBMS server daemon absent)

## Next Dependency-Ready Work Units (Post-RC / Blocker Resolution)

1. Upon arrival of official ITERA module PDFs & syllabus policies (`BLK-SOURCE-CN`, `BLK-SOURCE-DB`, `BLK-SOURCE-OOP`), run live qualification (`AC-08.T04`) against the real modules.
2. Upon provisioning multi-platform runners (`BLK-PLATFORM-MATRIX`) or host native tools (`tesseract` for `BLK-OCR-TESSERACT`, `gitleaks`, active SecretService keyring, configured DBMS server), execute matrix/tool qualification (`AC-12.T03`).
