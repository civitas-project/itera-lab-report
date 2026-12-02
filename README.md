<!-- @gov:README-HEADER -->
# LAPRAK

> **Private, agentic laboratory report production system for Institut Teknologi Sumatera (ITERA) Informatics Engineering (`laprak` `0.1.0a1`, CPython 3.14).**

---

<!-- @gov:README-SUMMARY -->
## Overview

`laprak` is a terminal-only Python 3.14 system implementing the clean-slate specification in [LAPRAK_BLUEPRINT.md](LAPRAK_BLUEPRINT.md). One writable Authority service owns an append-only SQLite event log (`BEGIN IMMEDIATE`) and domain-separated Content-Addressed Storage (`CAS`) with `ProtectedRef` payload separation and monotonic erasure barriers. All interfaces (Typer CLI, Textual operator TUI, official MCP stdio/HTTP server, typed Python SDK, and optional `pydantic-ai-slim` planning adapter) submit validated `CommandRequest` envelopes through the same Authority gateway. Document generation compiles strict Semantic IR (`SemanticDocument`) through isolated Typst templates (`b5.typ`, `a4.typ`), runs independent PDF/SVG geometry and font verification (`PdfSvgDocumentVerifier`), and packs reproducible submission archives (`DeterministicZipPackager`) while stateless workers execute course plugins under fail-closed Linux `bubblewrap` confinement.

---

<!-- @gov:README-PREREQ -->
## Target Platforms

Declared target combinations in [profiles/target-matrix.toml](profiles/target-matrix.toml):

- **Linux `x86_64`**<br>
  `VERIFIED` on Void Linux `6.18.62_1` with CPython `3.14.8` and `bubblewrap` `0.13.1` (`--unshare-all --cap-drop ALL --clearenv`).
- **Linux `aarch64`, macOS `x86_64`, macOS `arm64`, Windows `x86_64`**<br>
  `BLOCKED` (`BLK-PLATFORM-MATRIX`): Tier-2 OS isolation (Seatbelt / Job Object + AppContainer) fails closed until verified on native CI hardware runners.

## Prerequisites

- **Python & Package Manager**<br>
  CPython `>=3.14,<3.15` (verified `3.14.8`) and `uv` (`uv sync --locked --all-groups`).
- **Required Local Render & Persistence Tools**<br>
  Typst `>= 0.15.0` (verified `0.15.1`) and SQLite `>= 3.45.0` (verified `3.53.4`).
- **Security & Course Runtimes**<br>
  Linux `bubblewrap` (`bwrap`) with `prlimit` for isolated plugins; optional `javac`/`java` (OpenJDK `>= 17`) for OOP proofs, `pdftotext` for layout checks, `tesseract` for image-only PDF OCR (`BLK-OCR-TESSERACT`), and local PlantUML (`asep render` / `render_diagrams`) for architecture diagram SVGs.

---

<!-- @gov:README-HIGHLIGHTS -->
## Architecture Highlights

- **Single Transaction Authority**<br>
  `AuthorityService` and `AuthorityRuntime` own all writes in `BEGIN IMMEDIATE` transactions with `(scope_ref, command_id)` deduplication, optimistic stream revisions, and fenced worker leases (`ADR-0001`, `ADR-0004`).
- **Pure Functional Domain Core**<br>
  `laprak.domain` imports zero frameworks, SQLite, network clients, or filesystem I/O, enforced by four `import-linter` contracts and AST tests in [tests/contract/test_import_boundaries.py](tests/contract/test_import_boundaries.py).
- **Protected CAS & Erasure Barrier**<br>
  Sensitive payloads use blob-before-reference staging, SHA-256 verification, pin-aware garbage collection, and backup restore barriers preventing deleted payload resurrection (`ADR-0002`).
- **Multi-Layer Document & Archive Gates**<br>
  `PdfSvgDocumentVerifier` checks page SVG `viewBox` dimensions, page-1 cover anchor alignment, font embedding, body margin overflow, and placeholder patterns independently of `typst` exit status, paired with hash-verified `DeterministicZipPackager`.
- **Course Plugin Roster**<br>
  Built-in manifests under `src/laprak/plugins/builtins/` cover `computer-networks` (B5, `ipaddress` VLSM/wildcard verification), `database` (B5, static SQL validation + `bwrap` SQLite execution), and `object-oriented-programming` (A4, `bwrap` `javac`/`java`, offline UML SVG, root `.java` ZIP packaging).

<!-- @gov:README-LAYOUT -->
### Workspace Layout

```text
.
├── LAPRAK_BLUEPRINT.md                    # Normative product & architecture specification
├── GEMINI_4_HYDROGEN_IMPLEMENTATION.md    # Milestone execution & verification directive
├── README.md                              # Project entrypoint, setup, gates, and governance map
├── ARCHITECTURE.md                        # System topology, boundaries, and BCE lifelines
├── MANUAL.md                              # Five-part Diátaxis operator & developer manual
├── CONTRIBUTING.md                        # Environment setup, boundary rules, and quality gates
├── SECURITY.md                            # Private vulnerability disclosure & SLA policy
├── CHANGELOG.md                           # Release history and verified capabilities
├── LICENSE                                # GNU Affero General Public License v3.0
├── NOTICE                                 # Provenance, legacy exclusion rules, and licensing
├── pyproject.toml                         # Build config, Ruff/BasedPyright/pytest/Import Linter rules
├── uv.lock                                # Locked dependency graph
├── profiles/                              # Host capability & cross-platform matrix manifests
├── src/laprak/                            # Single Python package (`domain`, `contracts`, `ports`,
│                                          # `application`, `governance`, `verification`, `adapters`,
│                                          # `infrastructure`, `plugins`, `resources`, `services`, `interfaces`)
├── tests/                                 # Unit, property, contract, integration, fault, conformance, e2e, benchmark
└── docs/                                  # Sphinx API docs, runbooks, ADRs, PlantUML diagrams, assurance records
```

### Software Configuration Items (SCI) Traceability Matrix

| Software Configuration Item | Scope | Primary Artifacts |
| :--- | :--- | :--- |
| **Pure Core & Contracts** | Immutable IDs, DAG, Semantic IR, reducers, upcasters, Pydantic DTOs | `src/laprak/domain/`, `src/laprak/contracts/`, `src/laprak/ports/` |
| **Authority, Gates & Verification** | Single-authority coordinator, `G0`-`G6` gates, PDF/SVG verifier | `src/laprak/application/`, `src/laprak/governance/`, `src/laprak/verification/` |
| **Adapters & Services** | SQLite/CAS, backup, PDF ingestor, Typst, PlantUML SVG, ZIP, HTTP/ASGI authority & worker | `src/laprak/adapters/`, `src/laprak/infrastructure/`, `src/laprak/services/` |
| **Course Plugins & Templates** | CN/DB/OOP plugins, `bwrap` isolator, parameterized `b5.typ` & `a4.typ` | `src/laprak/plugins/`, `src/laprak/resources/templates/` |
| **Interfaces** | Typer CLI, Textual TUI, official MCP server, typed SDK | `src/laprak/interfaces/{cli,tui,mcp,sdk}/` |
| **Assurance & Specs** | ADRs, conformance ledger, SBOM, Sphinx API docs, PlantUML SVGs | `docs/{adr,api,assurance,diagrams,runbooks}/`, `tests/` |

---

<!-- @lim:README-LIMITS -->
## Known Limitations

- `@lim:LIM-01` **External Course Material Blocked (`BLK-SOURCE-CN`, `BLK-SOURCE-DB`, `BLK-SOURCE-OOP`)**<br>
  Official course PDFs and instructor rubrics are not redistributed; course plugin conformance tests validate synthetic test-only fixtures until local official modules are supplied.
- `@lim:LIM-02` **Proprietary Fonts & Institutional Logos Excluded (`BLK-ASSETS-FONTS`, `BLK-ASSETS-LOGOS`)**<br>
  Licensed fonts and ITERA/FTI/IF logos are excluded from git and wheel distributions; configure explicit host font/asset paths locally when compiling institutional reports.
- `@lim:LIM-03` **Multi-Platform Matrix Blocked (`BLK-PLATFORM-MATRIX`)**<br>
  Only `linux-x86_64` has been built and verified end-to-end; `linux-aarch64`, `macos-*`, and `windows-x86_64` fail closed for Tier-2 isolation without native runners.
- `@lim:LIM-04` **Optional Host Tools (`BLK-OCR-TESSERACT`, `BLK-TOOLS-EXTERNAL`)**<br>
  OCR on scanned pages fails explicitly when `tesseract` is missing; headless environments without SecretService/KWallet (`fail.Keyring`) refuse plaintext secret storage (`BLK-KEYRING-HEADLESS`).
- `@lim:LIM-05` **Human Academic Authority Non-Waivable**<br>
  `UNKNOWN` or `PROHIBITED` academic policy blocks `G3`/`G5` finalization, and LMS upload remains outside application scope.

---

<!-- @gov:README-QUICKSTART -->
## Quick Start

Default Git fetch source is Codeberg, with GitHub synchronized as a mirror:

```bash
# 1. Clone repository (default upstream: Codeberg)
git clone https://codeberg.org/civitas-project/itera-lab-report
cd itera-lab-report

# 2. Install locked runtime and development groups
uv sync --locked --all-groups

# 3. Verify host runtime, Typst, SQLite, and bubblewrap probes
uv run --locked laprak version --json
uv run --locked laprak doctor --json

# 4. Initialize local SQLite + CAS authority workspace
uv run --locked laprak init --workspace-id ws_main --json

# 5. Run composite render -> verify -> ZIP pipeline
uv run --locked laprak produce --report-id demo_rep --title "Laporan Praktikum" --json
```

Expected output fields from `laprak produce --json`:
```text
{"page_count":3,"pdf_path":".../dist/demo_rep.pdf","pdf_sha256":"...","verified":true,"zip_path":".../dist/demo_rep.zip","zip_sha256":"..."}
```

---

<!-- @gov:README-CONTRIB -->
## Quality Gates

All quality gates must pass before tagging or pushing changes (detailed workflow in [CONTRIBUTING.md](CONTRIBUTING.md)):

```bash
uv lock --check
uv sync --locked --all-groups
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked basedpyright
uv run --locked lint-imports
uv run --locked pytest
uv run --locked sphinx-build -W -n -b html docs docs/_build
uv run --locked pip-audit
asep check
uv build
```

---

<!-- @gov:README-BENCH -->
## Benchmarks

<!-- @gov:BENCH-BASELINE -->
Measured local hardware baseline recorded in [docs/assurance/performance.md](docs/assurance/performance.md) (`2026-12-02`, synthetic test-only fixtures):
- **Baseline Hardware:** `Intel(R) Core(TM) i5-3320M CPU @ 2.60GHz` (dual-core 4-thread Ivy Bridge, no AVX2/FMA)
- **Operating Environment:** Void Linux `6.18.62_1` (`x86_64`), CPython `3.14.8`, SQLite `3.53.4`, Typst `0.15.1`, `bubblewrap 0.13.1`

| Workload | Rounds | Min (ms) | Median (ms) | Mean (ms) | Budget (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `revise` (selective DAG invalidation) | 5 | 3.6427 | 6.9889 | 6.5898 | <= 25.0 |
| `resume` (worker crash reconciliation) | 3 | 44.1696 | 60.1740 | 57.7615 | <= 200.0 |
| `parallel` (CN + DB `bwrap` plugins) | 3 | 73.2311 | 85.9617 | 85.3149 | <= 350.0 |
| `ingest` (page-linked PDF extraction) | 5 | 343.9074 | 451.3659 | 425.2943 | <= 1,500.0 |
| `rebuild` (offline hermetic Typst build) | 3 | 727.8841 | 740.3961 | 737.6262 | <= 2,000.0 |
| `produce` (render + SVG/PDF verify + ZIP) | 3 | 965.5554 | 1,176.2489 | 1,153.7692 | <= 3,500.0 |

Reproduce benchmark suite:

```bash
uv run --locked pytest tests/benchmark/test_m6_performance.py -v --benchmark-only
```

---

<!-- @gov:README-LEGAL -->
## Governance

| Governance Document | Traceability Tag | Scope |
| :--- | :--- | :--- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | `<!-- @gov:ARCH-OVERVIEW -->`<br>`@gov:ARCH-OVERVIEW` | Hexagonal boundaries, physical topology, BCE sequences, and architectural invariants |
| [MANUAL.md](MANUAL.md) | `<!-- @gov:MANUAL-HEADER -->`<br>`@gov:MANUAL-HEADER` | Diátaxis operator, developer, MCP agent, and recovery manual |
| [CONTRIBUTING.md](CONTRIBUTING.md) | `<!-- @gov:CONTRIB-VERIFY -->`<br>`@gov:CONTRIB-VERIFY` | Local verification gates, Typst invariants, and branch/commit conventions |
| [SECURITY.md](SECURITY.md) | `<!-- @gov:SEC-SLA -->`<br>`@gov:SEC-SLA` | Private vulnerability reporting channels, response SLAs, and sandbox boundaries |
| [CHANGELOG.md](CHANGELOG.md) | `<!-- @gov:GOV-RELEASE -->`<br>`@gov:GOV-RELEASE` | Semantic release notes and verified baseline records |
| [LAPRAK_BLUEPRINT.md](LAPRAK_BLUEPRINT.md) | Normative Specification | 78 IDDE decisions, 15 audit defaults, invariants `I-01`..`I-78`, acceptance `AC-01`..`AC-12` |
| [GEMINI_4_HYDROGEN_IMPLEMENTATION.md](GEMINI_4_HYDROGEN_IMPLEMENTATION.md) | Execution Directive | Milestone M0-M7 verification protocol and anti-drift constraints |
| [docs/assurance/traceability.md](docs/assurance/traceability.md) | Assurance Matrix | Traceability across acceptance cases, ADRs, SBOM, and open blockers |
| [LICENSE](LICENSE) & [NOTICE](NOTICE) | Legal Provenance | GNU Affero General Public License v3.0 (`AGPL-3.0-only`) obligations and exclusions |
