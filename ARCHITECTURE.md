# LAPRAK Architecture & Technical Topology

Architecture reference derived from [LAPRAK_BLUEPRINT.md](LAPRAK_BLUEPRINT.md) and verified against `src/laprak/` and `[tool.importlinter.contracts]` in [pyproject.toml](pyproject.toml).

---

<!-- @gov:ARCH-OVERVIEW -->
## 1. System Overview

LAPRAK uses a Hexagonal (Ports and Adapters) architecture paired with an Event-Sourced Single-Authority core and stateless fenced execution workers:

- **Authority Coordinator**<br>
  `AuthorityService` and `AuthorityRuntime` execute all state transitions inside serialized `BEGIN IMMEDIATE` SQLite transactions (`SQLiteEventStore`), backed by domain-separated Content-Addressed Storage (`CasProtectedStore`).
- **Pure Functional Kernel**<br>
  `laprak.domain` holds immutable value objects, scoped hierarchy aggregates (`Workspace -> Semester -> CourseInstance -> Report`), acyclic task DAG invalidation (`dag.py`), knowledge/grounding evaluators, Semantic IR (`ir.py`), event reducers, and schema upcasters (`UpcasterRegistry`) with zero IO or framework imports.
- **Stateless Worker & Isolation**<br>
  `WorkerRuntime` communicates exclusively through bearer-authenticated `/v1/*` Authority HTTP(S) APIs, claims monotonic fenced leases, executes plugins inside Linux `bubblewrap` (`bwrap`) namespaces with cleared environments and `prlimit` bounds, and returns signed candidate artifacts.
- **Verification & Packaging Pipeline**<br>
  Typst compilation (`TypstRendererAdapter`) runs inside an isolated `--root` staging directory; `PdfSvgDocumentVerifier` audits page `viewBox` dimensions, page-1 geometric anchors, font embedding, margin bounds, and banned unresolved template strings prior to canonical `DeterministicZipPackager` assembly.

![LAPRAK Hexagonal Architecture Overview](docs/diagrams/rendered/laprak_architecture_overview.svg)

```mermaid
flowchart TD
    H[Student / Operator] --> IFACE[CLI / TUI / SDK]
    AENT[External Agent] --> MCP[MCP stdio / HTTP]
    IFACE --> AUTH[AuthorityRuntime + AuthorityService]
    MCP --> AUTH
    AUTH --> STORE[(SQLite Event Store + Protected CAS)]
    AUTH -->|Durable OperationIntent + Fence Token| WORKER[WorkerRuntime]
    WORKER --> PLUGINS[PluginRegistry + Linux bwrap Sandbox]
    PLUGINS --> PIPELINE[Ingest -> Typst -> PdfSvgDocumentVerifier -> DeterministicZipPackager]
    PIPELINE -->|Candidate Artifacts| WORKER
    WORKER -->|Fenced Outcome| AUTH
```

---

<!-- @gov:ARCH-TOPOLOGY -->
## 2. Physical Directory Topology

```text
itera-lab-report/
├── pyproject.toml                         # Packaging (uv_build), ruff, basedpyright, pytest, import-linter, mutmut
├── uv.lock                                # Reproducible dependency lockfile
├── profiles/                              # Declared target OS/ABI/isolation capability profiles
│   ├── linux-x86_64-local.toml
│   └── target-matrix.toml
├── src/laprak/                            # Installable Python package
│   ├── __init__.py                        # Package name & version constants
│   ├── domain/                            # Pure core: commands, dag, decisions, errors, events, ids, ir,
│   │                                      # knowledge, reducers, scopes, state, upcasters, values
│   ├── contracts/                         # Strict Pydantic v2 wire & envelope schemas (extra="forbid")
│   ├── ports/                             # Protocol ports: clock, diagnostics, isolation, pipeline, store, transport
│   ├── application/                       # AuthorityService & host system diagnostics handlers
│   ├── governance/                        # Multi-stage gate evaluators (G0-G6)
│   ├── verification/                      # PdfSvgDocumentVerifier (SVG viewBox, anchors, pdfplumber, pypdfium2)
│   ├── adapters/                          # Outbound adapters implementing ports
│   │   ├── agent/                         # Optional pydantic-ai-slim planning adapter
│   │   ├── diagrams/                      # Offline PlantUML class/interface -> SVG renderer (defusedxml checked)
│   │   ├── packaging/                     # Reproducible ZIP packager & privacy exclusion scanner
│   │   ├── pdf/                           # pdfplumber + pypdfium2 + optional pytesseract PDF ingestor
│   │   ├── persistence/                   # SQLiteEventStore, CasProtectedStore, online backup & restore barriers
│   │   ├── rendering/                     # TypstRendererAdapter (--root confinement & markup/string escaping)
│   │   └── transport/                     # Bearer CredentialRegistry, FastAPI Authority HTTP/TLS server, HttpAuthorityClient
│   ├── infrastructure/                    # Host probes, empirically grounded workstation inspect, structlog/OTel, bootstrap
│   ├── plugins/                           # PluginRegistry (API pinning, hash checks, revocation) & BubblewrapSandboxRunner
│   │   └── builtins/                      # computer_networks (VLSM), database (SQLite/SQL), object_oriented_programming (Java/UML)
│   ├── resources/templates/               # Shared ISO B5 (`b5.typ`) and ISO A4 (`a4.typ`) Typst libraries
│   ├── services/                          # AuthorityRuntime coordinator & WorkerRuntime process entrypoint
│   └── interfaces/                        # User and agent frontends routing strictly through Authority
│       ├── cli/                           # Typer composite & resource CLI (`laprak`)
│       ├── tui/                           # Textual keyboard-first Operator Console
│       ├── mcp/                           # Official MCP SDK stdio & TLS streamable HTTP server
│       └── sdk/                           # Typed LaprakClient SDK
├── tests/                                 # Stratified suite (50 tests across 8 pytest markers)
│   ├── unit/                              # Pure domain DAG, reducers, smoke diagnostics
│   ├── property/                          # Hypothesis stateful oracle (replay == live state)
│   ├── contract/                          # Import Linter + AST domain purity checks
│   ├── integration/                       # SQLite concurrency, CAS pins/corruption, M2 Typst/PDF/ZIP slice
│   ├── fault/                             # Worker SIGKILL, lease expiry, partition, backup/restore barriers, upcasters
│   ├── conformance/                       # Isolation security, course plugins, B5 cover/mono/heading checks, threat suite
│   ├── e2e/                               # CLI/TUI/MCP/SDK equivalence and redaction checks
│   └── benchmark/                         # pytest-benchmark workloads
└── docs/                                  # Living specs, ADRs, Sphinx docs, diagrams, assurance artifacts
    ├── adr/                               # Accepted ADRs (ADR-0001..ADR-0005)
    ├── api/                               # Sphinx autodoc API index
    ├── runbooks/                          # Sphinx operations & recovery runbooks
    ├── diagrams/                          # PlantUML `.puml` sources & `rendered/*.svg` outputs
    └── assurance/                         # Traceability, completion ledger, conformance matrix, blockers, performance, SBOM
```

---

<!-- @gov:ARCH-BINDING -->
## 3. Formal Specification Alignment

- **Product & Technical Blueprint**<br>
  [LAPRAK_BLUEPRINT.md](LAPRAK_BLUEPRINT.md) defines the 78 IDDE decisions, 15 audit defaults, invariants `I-01`..`I-78`, and acceptance groups `AC-01`..`AC-12`.
- **Architecture Decision Records**<br>
  - [ADR-0001](docs/adr/ADR-0001-single-transaction-authority.md): Single Transaction Authority & SQLite Event Store
  - [ADR-0002](docs/adr/ADR-0002-cas-publication-and-erasure-barrier.md): CAS Publication & Erasure Barrier
  - [ADR-0003](docs/adr/ADR-0003-tiered-plugin-isolation-and-bwrap-linux.md): Tiered Plugin Isolation & Fail-Closed Linux Bubblewrap
  - [ADR-0004](docs/adr/ADR-0004-contract-versioning-and-durable-execution.md): Contract Versioning, Upcasting & Durable Execution Fencing
  - [ADR-0005](docs/adr/ADR-0005-python314-polars-rtcompat-and-headless-keyring.md): CPython 3.14 Compatibility (`polars[rtcompat]` & Keyring Fail-Closed)
- **Vector Diagrams & Assurance Evidence**<br>
  PlantUML sources live in `docs/diagrams/*.puml` with vector outputs in `docs/diagrams/rendered/*.svg`; traceability and SBOM live in `docs/assurance/`.

---

<!-- @gov:ARCH-LIFELINE -->
## 4. Cross-Module Data Flow Lifeline

The Boundary-Control-Entity sequence diagram below traces a command from operator/agent invocation through single-authority persistence, fenced worker execution, and verified packaging:

![Authority Worker BCE Sequence](docs/diagrams/rendered/laprak_authority_worker_bce.svg)

```mermaid
sequenceDiagram
    autonumber
    actor Operator
    participant Iface as CLI / TUI / MCP / SDK
    participant Auth as AuthorityRuntime + Service
    participant DB as SQLite WAL + CAS
    participant Worker as WorkerRuntime
    participant Box as bwrap / Typst / Verifier

    Operator->>Iface: Submit command or produce request
    Iface->>Auth: CommandRequest + expected_revisions
    Auth->>DB: BEGIN IMMEDIATE + dedup + append event + intent
    DB-->>Auth: Committed revisions + projection_watermark
    Worker->>Auth: Claim lease (Bearer token)
    Auth-->>Worker: attempt_id + monotonic fence_token
    Worker->>Box: Execute course plugin / Typst inside confined root
    Box-->>Worker: Output artifacts + diagnostics
    Worker->>Auth: Heartbeat + submit fenced attempt outcome
    Auth->>DB: Validate fence_token + commit G3/G4/G5 verdicts
    Auth-->>Iface: ResultEnvelope(ACCEPTED / CONFLICT / BLOCKED)
    Iface-->>Operator: Verified PDF + ZIP + ExitCode
```

---

<!-- @gov:ARCH-INVARIANTS -->
## 5. Architectural Boundary Invariants

1. **Pure Domain Isolation (AST + Import Linter Verified)**<br>
   `laprak.domain` forbids imports from `laprak.{contracts,ports,application,governance,verification,adapters,infrastructure,interfaces}` as well as `pydantic`, `fastapi`, `typer`, `textual`, `sqlite3`, `subprocess`, `socket`, and `pathlib`.
2. **Ports & Application Dependency Direction**<br>
   `laprak.ports` and `laprak.contracts` never import `governance`, `verification`, `adapters`, `infrastructure`, or `interfaces`. `laprak.application` and `laprak.governance` never import `adapters`, `infrastructure`, `interfaces`, or `sqlite3`. `laprak.interfaces` never imports `adapters` or `sqlite3`.
3. **Single Authority State Ownership**<br>
   Only `AuthorityRuntime` / `AuthorityService` may open writable SQLite connections (`BEGIN IMMEDIATE`, `FOREIGN KEYS = ON`) or mutate CAS storage. Workers and UI/CLI clients receive only scoped APIs or lease-authorized blob transfers.
4. **Fail-Closed Isolation, Network Bind, and Keyring Security**<br>
   Non-loopback HTTP/MCP binds reject plaintext HTTP without explicit TLS certificate and key paths (`validate_bind_security`); headless sessions reporting `fail.Keyring` refuse silent plaintext credential storage; Tier-2 plugins reject unsupported platforms or missing `bwrap` without falling back to bare `subprocess`.
5. **Independent Render & Privacy Verification**<br>
   Compiler exit code `0` never implies report validity. Every generated PDF passes `PdfSvgDocumentVerifier` (`viewBox`, cover anchor delta, font check, margin bounds, banned placeholders), and `DeterministicZipPackager` blocks `.laprak`, `profile.toml`, `.sqlite`, `.db`, `materials/`, `gap_register`, `assurance/`, and `private_evidence` entries.
