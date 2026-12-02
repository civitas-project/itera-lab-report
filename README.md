# itera-lab-report

Terminal-first Python 3.14 system for authoring, verifying, and packaging laboratory reports at Institut Teknologi Sumatera (ITERA) Informatics Engineering. One transactional Authority owns an append-only SQLite event log and domain-separated Content-Addressed Storage (`CAS`), while Typst templates (`b5.typ` and `a4.typ`), SVG/PDF verification gates, and Linux `bubblewrap` course plugins produce deterministic PDF and ZIP submissions across CLI, Textual TUI, MCP, and Python SDK interfaces.

## Requirements

- CPython `>=3.14,<3.15` and `uv >=0.13.9`
- Typst `>=0.15.0` and SQLite `>=3.45.0`
- Linux `bubblewrap` (`bwrap`) with `prlimit` for isolated plugin execution on `linux-x86_64` (unsupported OS isolators fail closed)
- Optional host tools: OpenJDK `>=17` (`javac`/`java` for OOP code verification), `pdftotext`, and `tesseract` for scanned PDF OCR

## Quick Start

Default Git fetch upstream points to Codeberg, with GitHub synchronized as a mirror.

```bash
git clone https://codeberg.org/civitas-project/itera-lab-report
cd itera-lab-report

uv sync --locked --all-groups
uv run --locked itera-lab-report version --json
uv run --locked itera-lab-report doctor --json

uv run --locked itera-lab-report init --workspace-id ws_main --json
uv run --locked itera-lab-report produce \
  --report-id demo_rep \
  --title "Laporan Praktikum" \
  --student-name "Nama Mahasiswa" \
  --student-nim "123140000" \
  --assistant "Asisten Praktikum" \
  --json
```

`itera-lab-report produce --json` prints the verified output paths and SHA-256 digests:

```json
{
  "pdf_path": ".../dist/demo_rep.pdf",
  "zip_path": ".../dist/demo_rep.zip",
  "page_count": 3,
  "verified": true,
  "pdf_sha256": "...",
  "zip_sha256": "..."
}
```

## Capabilities

- Single-authority persistence (`AuthorityService` and `AuthorityRuntime`) serializes writes inside `BEGIN IMMEDIATE` SQLite transactions with `(scope_ref, command_id)` deduplication, optimistic revision checks, and monotonically fenced worker leases.
- Pure functional domain core (`itera_lab_report.domain`) isolates immutable IDs, scoped hierarchy aggregates (`Workspace`, `Semester`, `CourseInstance`, `Report`), acyclic task DAG invalidation, Semantic IR, event reducers, and schema upcasters from external framework and IO imports.
- Protected storage (`CasProtectedStore`) enforces blob-before-reference staging, SHA-256 integrity, pin-aware garbage collection, and persistent erasure barriers so backup restores never resurrect erased sensitive data.
- Independent verification (`PdfSvgDocumentVerifier`) checks rendered SVG `viewBox` dimensions, page-1 cover anchor alignment, font embedding, margin overflow bounds, and placeholder rules before `DeterministicZipPackager` builds archives.
- Built-in course plugins under `src/itera_lab_report/plugins/builtins/` support `computer-networks` (ISO B5, `ipaddress` VLSM and OSPF wildcard verification), `database` (ISO B5, static SQL screening and sandboxed SQLite execution), and `object-oriented-programming` (ISO A4, sandboxed `javac`/`java` execution, offline UML SVG generation, and root `.java` packaging).
- Multi-interface parity exposes identical revision-checked commands across the Typer CLI (`itera-lab-report`), keyboard-driven Textual operator console (`itera-lab-report tui`), official MCP stdio/HTTP server (`itera-lab-report mcp`), and typed Python SDK (`IteraLabReportClient`).

## Repository Layout

```text
.
├── README.md                  # Project overview, quick start, and development checks
├── ARCHITECTURE.md            # Hexagonal boundaries, physical topology, and ADRs
├── MANUAL.md                  # Operator, course plugin, TUI, MCP, and recovery manual
├── DESIGN.md                  # TUI, Sphinx HTML, and SVG diagram color/type tokens
├── CONTRIBUTING.md            # Development environment, commit conventions, and checks
├── SECURITY.md                # Supported versions, private disclosure, and trust boundaries
├── CHANGELOG.md               # Release history
├── LICENSE                    # GNU Affero General Public License v3.0
├── NOTICE                     # Copyright owner attribution and excluded asset rules
├── pyproject.toml             # Packaging (uv_build), Ruff, BasedPyright, Import Linter, pytest
├── uv.lock                    # Locked Python dependency graph
├── profiles/                  # Declared OS/ABI/isolation profiles and target matrix
├── src/itera_lab_report/      # Installable Python package
├── tests/                     # Unit, property, contract, integration, fault, conformance, e2e, benchmark suites
└── docs/                      # Sphinx API/runbook docs, ADRs, PlantUML SVGs, compatibility matrices, SBOM
```

## Known Scope and Limitations

- Linux `x86_64` with `bubblewrap` is built and verified end-to-end; `linux-aarch64`, `macos-x86_64`, `macos-arm64`, and `windows-x86_64` remain blocked for isolated Tier-2 execution without native platform runners.
- Official course module PDFs, proprietary fonts, and ITERA/FTI/IF logo assets are excluded from git and distribution wheels; supply local font directories and cleared asset paths when rendering institutional submissions.
- Scanned PDF OCR requires host `tesseract`, headless sessions lacking SecretService or KWallet refuse silent plaintext credential storage, and external simulator or institutional DBMS checks rely on authorized manual evidence.
- Non-loopback Authority or MCP HTTP binds require explicit `--tls-cert` and `--tls-key` files and fail closed otherwise.

## Development Checks

Run the repository quality suite locally before committing:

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
uv build
```

Run performance benchmarks separately:

```bash
uv run --locked pytest tests/benchmark/test_m6_performance.py -v --benchmark-only
```

## Documentation Index

| Document | Scope |
| :--- | :--- |
| [MANUAL.md](MANUAL.md) | Quickstart, course plugin workflows, TUI, MCP tools, CLI grammar, and recovery runbooks |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Hexagonal boundaries, module layout, diagram assets, ADRs, and invariants |
| [DESIGN.md](DESIGN.md) | Visual tokens for TUI contrast themes, diagrams, and Sphinx styles |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Environment setup, branch/commit style, template invariants, and checks |
| [SECURITY.md](SECURITY.md) | Supported versions, private vulnerability disclosure, and sandbox boundaries |
| [CHANGELOG.md](CHANGELOG.md) | Release changelog |
| [docs/assurance/conformance_matrix.md](docs/assurance/conformance_matrix.md) | Platform matrix and optional dependency extras |
| [docs/assurance/blockers.md](docs/assurance/blockers.md) | External course material, font/logo, platform, and tool gaps |
| [docs/assurance/performance.md](docs/assurance/performance.md) | Benchmark workloads, regression budgets, and measurement method |
| [LICENSE](LICENSE) & [NOTICE](NOTICE) | GNU AGPL-3.0 terms, attribution, and distribution exclusions |

## License

Copyright (c) 2026 Dzulkifli Anwar. Licensed under the GNU Affero General Public License v3.0 (`AGPL-3.0-only`). See [LICENSE](LICENSE) and [NOTICE](NOTICE).
