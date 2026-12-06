# Changelog

All notable changes to `itera-lab-report` are documented in this file following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## Unreleased — remediation closure

- Durable gate verdicts (G3/G4) now gate `FINALIZE_REPORT`; G0/G1/G2/G6 evaluators added.
- Exact dedup reauthorization; purpose/attempt-bound blob staging with actor/scope binding.
- Storage generation identity, journaled restore recovery, abandoned snapshot-pin recovery, fresh-target erasure horizon policy.
- MCP HTTP real TLS via uvicorn + enforced single-principal bearer mapping; remote report overview parity with byte budgets.
- Document verifier checks embedded font programs and full body geometry (words/images/tables, both axes).
- Tier-0 cooperative cancellation with poisoned attempt roots and abandoned-thread cap.
- CLI `produce` is an explicitly labeled candidate (G4 recorded, not finalized); SDK produce stages before publishing.

## [0.1.0a1] - 2026-12-02

### Added

- Transactional single-authority event store (`SQLiteEventStore` with `BEGIN IMMEDIATE` and schema upcasters), domain-separated Content-Addressed Storage (`CasProtectedStore`), pin-aware garbage collection, online backups, and persistent `erasure_barriers` for deleted sensitive data.
- Typed Python domain core (`itera_lab_report.domain`), strict Pydantic v2 contracts (`extra="forbid"`), acyclic task DAG invalidation (`dag.py`), deterministic claim-evidence-source grounding, and `G0`-`G6` verification gates.
- HTTP/ASGI Authority transport (`FastAPI` and `Uvicorn`) with bearer authentication, fail-closed TLS enforcement on non-loopback binds, durable `OperationIntent` leases with monotonic fence tokens, and `outcome_unknown` reconciliation.
- Fail-closed Linux `bubblewrap` sandbox runner (`BubblewrapSandboxRunner`) and course plugin registry covering `computer-networks` (ISO B5, `ipaddress` VLSM checks), `database` (ISO B5, static SQL checks and sandboxed SQLite execution), and `object-oriented-programming` (ISO A4, sandboxed `javac`/`java` execution and offline UML SVG generation).
- PDF ingestion (`pdfplumber`, `pypdfium2`, optional `pytesseract`), isolated Typst rendering (`b5.typ` and `a4.typ`), independent SVG/PDF verification (`PdfSvgDocumentVerifier`), and reproducible submission packaging (`DeterministicZipPackager`).
- Unified Typer CLI (`itera-lab-report`), keyboard-driven Textual Operator Console (`IteraLabReportOperatorApp` with dark/light mode toggle and responsive layout), official MCP stdio/HTTP server, typed Python SDK (`IteraLabReportClient`), and Sphinx API/runbook documentation.
