# Architecture and Physical Topology

Technical architecture of `itera-lab-report`, aligned with `src/itera_lab_report/` and `[tool.importlinter.contracts]` in [pyproject.toml](pyproject.toml).

## 1. System Overview

`itera-lab-report` combines a Hexagonal (Ports and Adapters) package structure with an Event-Sourced Single-Authority core and stateless fenced workers.

- `AuthorityService` and `AuthorityRuntime` execute every mutation inside serialized `BEGIN IMMEDIATE` SQLite transactions (`SQLiteEventStore`), backed by domain-separated Content-Addressed Storage (`CasProtectedStore`).
- `itera_lab_report.domain` contains immutable value objects, scoped hierarchy aggregates (`Workspace -> Semester -> CourseInstance -> Report`), acyclic task DAG invalidation (`dag.py`), grounding evaluators, Semantic IR (`ir.py`), event reducers, and schema upcasters (`UpcasterRegistry`) with zero IO or framework imports.
- `WorkerRuntime` communicates exclusively through bearer-authenticated `/v1/*` Authority HTTP(S) endpoints, claims monotonically fenced leases, runs plugins inside Linux `bubblewrap` (`bwrap`) namespaces with cleared environments and `prlimit` bounds, and submits candidate artifacts.
- `TypstRendererAdapter` compiles templates inside a confined `--root` staging directory, `PdfSvgDocumentVerifier` checks page SVG `viewBox` dimensions, page-1 cover anchors, fonts, margins, and placeholders, and `DeterministicZipPackager` builds reproducible archives.

![itera-lab-report Hexagonal Architecture Overview](docs/diagrams/rendered/architecture_overview.svg)

## 2. Physical Directory Layout

```text
itera-lab-report/
├── pyproject.toml                         # Build config (uv_build), ruff, basedpyright, pytest, import-linter
├── uv.lock                                # Locked dependency graph
├── DESIGN.md                              # UI contrast palettes, typography, and diagram tokens
├── profiles/                              # Host capability profile and target matrix TOML manifests
│   ├── linux-x86_64-local.toml
│   └── target-matrix.toml
├── src/itera_lab_report/                  # Installable Python package
│   ├── __init__.py                        # Distribution metadata and version constants
│   ├── domain/                            # Pure kernel: commands, dag, decisions, errors, events, ids, ir,
│   │                                      # knowledge, reducers, scopes, state, upcasters, values
│   ├── contracts/                         # Strict Pydantic v2 wire and envelope schemas (extra="forbid")
│   ├── ports/                             # Protocol interfaces: clock, diagnostics, isolation, pipeline, store, transport
│   ├── application/                       # AuthorityService and host system diagnostics handlers
│   ├── governance/                        # Multi-stage verification gate evaluators (G0-G6)
│   ├── verification/                      # PdfSvgDocumentVerifier (SVG viewBox, anchors, pdfplumber, pypdfium2)
│   ├── adapters/                          # Outbound adapters implementing ports
│   │   ├── agent/                         # Optional pydantic-ai-slim planning adapter
│   │   ├── diagrams/                      # Offline PlantUML class/interface SVG renderer
│   │   ├── packaging/                     # Reproducible ZIP packager and privacy path filter
│   │   ├── pdf/                           # pdfplumber + pypdfium2 + optional pytesseract PDF ingestor
│   │   ├── persistence/                   # SQLiteEventStore, CasProtectedStore, backup, and erasure barriers
│   │   ├── rendering/                     # TypstRendererAdapter (--root confinement and escaping)
│   │   └── transport/                     # CredentialRegistry, FastAPI Authority server, HttpAuthorityClient
│   ├── infrastructure/                    # Host probes, workstation inspect, structlog/OTel, bootstrap
│   ├── plugins/                           # PluginRegistry and BubblewrapSandboxRunner
│   │   └── builtins/                      # computer_networks, database, object_oriented_programming
│   ├── resources/templates/               # Parameterized ISO B5 (b5.typ) and ISO A4 (a4.typ) Typst templates
│   ├── services/                          # AuthorityRuntime coordinator and WorkerRuntime entrypoint
│   └── interfaces/                        # Frontends routing through Authority
│       ├── cli/                           # Typer CLI (itera-lab-report)
│       ├── tui/                           # Textual operator console (IteraLabReportOperatorApp)
│       ├── mcp/                           # Official MCP stdio and HTTP/TLS server
│       └── sdk/                           # Typed IteraLabReportClient SDK
├── tests/                                 # Unit, property, contract, integration, fault, conformance, e2e, benchmark suites
└── docs/                                  # ADRs, Sphinx API/runbook docs, PlantUML SVGs, compatibility & performance docs
    ├── _static/                           # Sphinx Alabaster CSS overrides (custom.css)
    ├── adr/                               # Architecture Decision Records (ADR-0001..ADR-0005)
    ├── api/                               # Sphinx autodoc API index
    ├── runbooks/                          # Sphinx operations and recovery runbooks
    ├── diagrams/                          # PlantUML .puml sources and rendered/*.svg outputs
    └── assurance/                         # Compatibility matrix, known gaps, benchmark baseline, CycloneDX SBOM
```

## 3. Architecture Decision Records and Visual Assets

- [ADR-0001](docs/adr/ADR-0001-single-transaction-authority.md) defines Single Transaction Authority and SQLite Event Store serialization.
- [ADR-0002](docs/adr/ADR-0002-cas-publication-and-erasure-barrier.md) defines CAS Blob-before-Reference publication and permanent erasure barriers.
- [ADR-0003](docs/adr/ADR-0003-tiered-plugin-isolation-and-bwrap-linux.md) defines Tiered Plugin Isolation and fail-closed Linux `bubblewrap`.
- [ADR-0004](docs/adr/ADR-0004-contract-versioning-and-durable-execution.md) defines contract versioning, minor schema upcasting, and monotonic fence tokens.
- [ADR-0005](docs/adr/ADR-0005-python314-polars-rtcompat-and-headless-keyring.md) documents CPython 3.14 non-AVX2 `polars[rtcompat]` selection and fail-closed keyring checks.
- PlantUML diagram sources reside in [docs/diagrams/](docs/diagrams/README.md) with compiled vector SVGs under `docs/diagrams/rendered/`.

## 4. Command and Worker Sequence

The sequence diagram below traces a command from operator or agent submission through single-authority persistence, fenced worker execution, and verified artifact packaging:

![Authority Worker BCE Sequence](docs/diagrams/rendered/authority_worker_bce.svg)

## 5. Architectural Boundary Invariants

1. `itera_lab_report.domain` forbids imports from outer package layers (`contracts`, `ports`, `application`, `governance`, `verification`, `adapters`, `infrastructure`, `interfaces`) as well as `pydantic`, `fastapi`, `typer`, `textual`, `rich`, `mcp`, `sqlite3`, `pdfplumber`, `pypdfium2`, `PIL`, `networkx`, `structlog`, `opentelemetry`, `platformdirs`, `keyring`, `pydantic_ai`, and `subprocess` (verified by `lint-imports` and [test_import_boundaries.py](tests/contract/test_import_boundaries.py)).
2. `itera_lab_report.ports` and `itera_lab_report.contracts` never import `governance`, `verification`, `adapters`, `infrastructure`, or `interfaces`; `application` and `governance` never import `adapters`, `infrastructure`, `interfaces`, or `sqlite3`; `interfaces` never imports `adapters` or `sqlite3`.
3. Only `AuthorityRuntime` and `AuthorityService` open writable SQLite connections (`BEGIN IMMEDIATE`, `FOREIGN KEYS = ON`) or mutate CAS files directly; workers and frontends operate solely through validated envelopes or lease-authorized transfers.
4. Non-loopback HTTP/MCP binds reject plaintext HTTP without valid `--tls-cert` and `--tls-key` files (`validate_bind_security`), headless sessions reporting `fail.Keyring` refuse silent plaintext credential storage, and Tier-2 plugins reject missing `bwrap` or unsupported OS isolators without falling back to bare `subprocess`.
5. Compiler exit code `0` never implies report validity: every rendered PDF must pass `PdfSvgDocumentVerifier` (`viewBox`, page-1 cover anchor tolerances, embedded font families, margin overflow checks, and banned placeholder checks), and `DeterministicZipPackager` blocks internal workspace files, databases, and private paths.


## 6. Remediation closure topology

- **Gate verdict stream**: durable `GateVerdictRecord` entries live on
  `gate:{report_id}` streams (separate from the report stream so recording a
  verdict never advances the verified report revision). `FINALIZE_REPORT`
  revalidates G3/G4 PASS bindings in the same transaction; the adapter
  cross-checks `package_sha256` against the staged CAS digest.
- **Storage generations**: each SQLite file carries `storage_identity`;
  caches key on identity + watermark. Restore publication is journaled
  (`cas_store.recover_pending_restore` runs on CAS open): `prepared` rolls
  back, `committed` rolls forward. Backup snapshot pins carry owner pid and
  are reconciled by GC after owner death.
- **Staging binding**: `protected_refs` rows carry `staged_by_actor` /
  `staged_scope_ref` for transport-staged blobs; consumption by another
  actor is rejected in the write transaction.
- **MCP HTTP**: TLS is served by uvicorn over the MCP Starlette app (the
  locked SDK exposes no TLS kwargs); authentication is single-principal.
