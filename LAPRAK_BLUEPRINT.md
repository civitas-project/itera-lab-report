# LAPRAK - Architecture and Product Blueprint

**Revision:** 1.0 | **Date:** 2026-12-02 (Asia/Jakarta)  
**Status:** implementation baseline; not an implemented or certified release  
**Audience:** maintainer, implementation agents, verifiers, course-plugin authors  
**Project:** Private, agentic Lab Report Production System for ITERA Informatics  
**Companion:** `GEMINI_4_HYDROGEN_IMPLEMENTATION.md`

---

## 0. Normative status and decision authority

This blueprint consolidates the 78 IDDE decisions across eight domains, the subsequent user-approved Python direction and technology baseline, and 15 cross-domain audit resolutions. `MUST`, `MUST NOT`, `SHOULD`, and `MAY` express requirement strength. A gate is satisfied by recorded evidence, not by a model's assertion.

The user selected Ruff and uv explicitly, approved the Python baseline including minimal distributed roles, and delegated the remaining technology selection. The earlier 15 audit alternatives were presented but were not individually selected. This blueprint adopts resolution A for all 15 as **delegated design defaults**, not as historical user votes. They preserve the selected capabilities while limiting implementation complexity; review them through governed change control if a demonstrable feasibility issue arises. Do not repeat the entire IDDE. Decisions about official academic policies, unavailable experiments, real credentials, and destructive actions are not delegated to an implementation agent.

### 0.1 Source precedence

1. Explicit user decisions in the IDDE conversation, including the subsequent Python approval.
2. This blueprint's normative requirements, approved amendments, and frozen acceptance baseline.
3. Verified, applicable academic policy and original module instructions for a specific report. A conflict between academic policy and a proposed feature blocks that activity; neither an agent nor a maintainer can waive a real academic restriction.
4. Versioned technical contracts, ADRs, and acceptance tests derived from the above. If they disagree, diagnose and reconcile; do not silently weaken the blueprint to make a test pass.
5. Legacy repository documents and assets as candidates only; external reference documentation as supporting evidence.

No reverse compatibility to the Rust implementation, legacy workspace schema, CLI grammar, or agent instructions is required. Preserve the original archive; do not destroy existing reports, dirty changes, or source evidence. Compatibility obligations in this blueprint apply to the **new Python system after release**, not Rust.

### 0.2 Known evidence gaps

- `Template-Laprak.zip` contains legacy course references, templates, sample evidence and code but no module PDF. Actual course policies, official instructions, current AI permissions, official naming/ZIP requirements, and reference layout baselines still need authoritative evidence. A legacy claim of compliance is not verification.
- Legacy `README.md` calls the license permissive, but `LICENSE` and `NOTICE` specify AGPL-3.0. Preserve applicable obligations and provenance. Private distribution does not automatically remove licensing duties. Do not relicense reused code/assets by assumption. Do not distribute bundled proprietary fonts or logos without rights. Resolve license/asset usage before distributing artifacts.
- No concrete dependency lock, sandbox implementation, runtime compatibility test, benchmark, renderer validation, or release acceptance test has been run for this new system. All tooling and target profiles below are design selections, not measured results.
- The three TypeScript reference files (`typescript-tsconfig.md`, `biome-linter-formatter.md`, `typedoc-tsdoc.md`) express engineering goals, not Python configuration files. Preserve strictness, hygiene, explicit visibility, and documentation validation; do not install their JavaScript tooling.

## 1. Product charter

### 1.1 Problem and success

A student needs to turn course materials, authentic practical work, academic reasoning, and format rules into a verified PDF plus course-specific submission package, without manually coordinating repetitive steps or making an agent reread everything. The system coordinates the production lifecycle; it does not claim omniscience, invent observations, replace academic authorization, or submit work on the student's behalf automatically.

**Optimization order:** academic correctness is a non-waivable acceptance constraint. Within the feasible set, optimize production efficiency (including time, tokens, and computation), developer experience, and user experience. No numeric trade-off weights were chosen by the user; optimize measured bottlenecks instead of inventing weights or optimizing a proxy such as coverage alone.

**Product scope:** private ITERA Informatics-first tool, terminal-only, extensible course plugins, hybrid practical execution, runtime-independent external/embedded agents. Typst is the first and only required production renderer in the initial release. Human authority and system-enforced state are both required. The system generates a submission-ready artifact; uploading it to an LMS is out of scope unless separately authorized in a future specification.

**Non-goals:** public plugin marketplace, university-wide/general-purpose document platform, GUI/web authoring frontend, Rust migration layer, universal academic policy engine capable of deciding truth automatically, training a model, arbitrary shell execution as a public tool, arbitrary speculative adapters, autonomous grading, full distributed database, orchestration cluster, and supporting every possible course or renderer at release 1.

### 1.2 Bounded initial release

Release 1.0 is a **Full Specification Release** within a bounded acceptance baseline. Internal prereleases and vertical slices are encouraged, but no stable tag may omit a mandatory capability or hide an unsupported official platform. Proposed frozen roster, chosen from the three legacy course roots: Computer Networks (`computer-networks`), Database Systems (`database`), Object-Oriented Programming (`object-oriented-programming`). No additional course is mandatory absent explicit change control. A qualified course plugin must support at least one source-grounded end-to-end module/workflow, extensible to further modules by data or narrow extension points. Do not imply all modules are supported; capability manifests enumerate qualified modules and execution modes. Module PDFs and applicable academic permissions are external prerequisites; unavailable prerequisites block real-report qualification, not unrelated software development.

Target CPython 3.14.x, pinned patch per release profile. Initial official target matrix (design default based on legacy targets, not verified): Linux x86_64 and aarch64, macOS x86_64 and arm64, Windows x86_64. Each OS profile records exact OS versions, ABI, terminal, Python patch, compiler, fonts and toolchain availability. All five target combinations must pass applicable mandatory gates and wheel/standalone smoke tests before stable release. A capability that requires unavailable hardware or a licensed simulator must provide the specified authorized manual-evidence path; do not label an unavailable automated executor as supported. Mandatory isolation capability must pass negative tests or remain blocked. Unavailable runners or toolchains are release blockers, not `skip`-as-pass. A change to the frozen roster, platform targets, or mandatory capabilities requires explicit approval.

### 1.3 Product workflow and trust model

```mermaid
flowchart TD
    H[Student / Maintainer] --> I[CLI / TUI / SDK]
    X[External agent] --> M[MCP / SDK]
    E[Optional embedded agent] --> M
    I --> A[Authority: validate commands and own canonical state]
    M --> A
    A --> S[(SQLite event store + protected CAS)]
    A --> W[Local or remote capability worker]
    W --> P[Course execution / extraction / Typst / verification]
    P --> W
    W -->|Result candidate + provenance| A
    A --> D{Required gates and checkpoints satisfied?}
    D -->|No| B[Draft / blocked / intervention queue]
    B --> A
    D -->|Yes| R[Reproducible PDF + ZIP + private assurance record]
```

External and embedded agents are replaceable clients. LLM reasoning is probabilistic; authority checks structural invariants, verified evidence, and policy, not the model's confidence. An academic result that cannot be determined must be blocked or truthfully represented as uncertainty when permitted by the applicable rule. Human approval never makes fabricated evidence authentic.

## 2. IDDE decision ledger (78 decisions)

Legend: **U** = explicit user selection; **S** = superseded by approved Python direction; **D** = derived implementation detail. All U decisions remain normative unless explicitly superseded. The acceptance groups in section 12 trace these decisions to tests.

| ID | Selected decision | Binding consequence |
|---|---|---|
| 1.1 | U B - Lab Report Production System | End-to-end report lifecycle. |
| 1.2 | U B - ITERA Informatics-first | Three initial course candidates; no universality assumption. |
| 1.3 | U C - Extensible Plugin System | Course/engine/execution extension contracts. |
| 1.4 | U C - Agentic Production | Agent-driven workflow subject to policy and verification. |
| 1.5 | U Custom | Academic correctness absolute; optimize efficiency and DX/UX. |
| 1.6 | U C - Clean-slate Product | Rebuild; no source architecture inheritance. |
| 2.1 | U C - Hierarchical Workspace | Student/workspace -> semester -> course -> report. |
| 2.2 | U C - Evidence-linked Knowledge Model | Requirements, claims, sources and evidence are linked entities. |
| 2.3 | U C - Dependency-driven Workflow | DAG and dependency readiness drive execution. |
| 2.4 | U C - Hybrid Execution | Automated where authorized, manual evidence where necessary. |
| 2.5 | U C - Risk-classified Blocking | Local draft progress; required gaps block finalization. |
| 2.6 | U C - Automatic Dependency Invalidation | Relevant revisions mark downstream derivations stale. |
| 2.7 | U C - Event-sourced Lifecycle | Event log is the reconstruction source of official state. |
| 2.8 | U C - Reproducible Submission | Manifest and supported-profile rebuild. |
| 3.1 | U C - Runtime-independent Dual Mode | External harness and optional embedded agent use same contract. |
| 3.2 | U C - System-governed State with Human Authority | Validated commands only; bounded human decision authority. |
| 3.3 | U C - Policy-driven Delegation | Course policy defines permitted decision classes. |
| 3.4 | U C - Governed Capability Execution | Actor, workspace, task and risk-scoped execution. |
| 3.5 | U C - Typed Evidence & Attestation | Provenance and trust level required. |
| 3.6 | U C - Risk-based Verification | Deterministic first, independent semantic/human where needed. |
| 3.7 | U C - Policy-defined Checkpoints | Required checkpoint cannot be bypassed; external submission separate. |
| 3.8 | U C - Orchestrator-independent Collaboration | Ownership, revision, atomic transition and conflict handling. |
| 4.1 | U B - Engine-independent with Typst-first | Stable rendering port; no second production renderer required. |
| 4.2 | U C - Extensible Semantic IR | Typed canonical semantic nodes and constrained extension nodes. |
| 4.3 | U C - Composable Template Contracts | Explicit precedence and validated composition. |
| 4.4 | U C - Governed Dual Authoring | Structured commands and revision-aware import. |
| 4.5 | U C - Provenance-aware Asset Pipeline | Original evidence and transformation lineage retained. |
| 4.6 | U C - Unified Academic Reference Model | Public citations separate from private provenance. |
| 4.7 | U C - Multi-layer Conformance | Semantic, structural, rendered and risk-based visual checks. |
| 4.8 | U C - Hermetic Reproducibility | Controlled profile; binary equality when supported. |
| 4.9 | U C - Governed Template Evolution | Immutable versions and explicit validated upgrades. |
| 5.1 | S C - Dual-runtime Support | Superseded: CPython 3.14.x; no Bun/Node runtime parity obligation. |
| 5.2 | U C - Distributed Service Architecture | Approved minimal roles: authority + worker; local/remote. |
| 5.3 | U A - Single Package, Modular Internals | One distribution with modular internal boundaries. |
| 5.4 | U Custom - Hexagonal + Functional Core | Pure decisions/reducers, IO through ports and adapters. |
| 5.5 | U B - Embedded Transactional Event Store | SQLite owned by authority. |
| 5.6 | U C - Transactional Multi-stream Consistency | Atomic multi-stream commit, revision checks, projection watermark. |
| 5.7 | U C - CAS with Workspace Projection | Immutable canonical bytes; editable candidate projection. |
| 5.8 | U C - Tiered Plugin Execution | Declarative/trusted/isolated tiers. |
| 5.9 | U C - Unified Versioned Contracts | Runtime schemas, versioned commands/events/API/SDK. |
| 5.10 | U C - Durable Operation Protocol | Persist intent, results, leases/fencing and reconciliation. |
| 5.11 | U C - Governed Engineering Profiles | Python Ruff/uv/BasedPyright/etc.; typed scoped exceptions. |
| 6.1 | U C - Unified Human-Agent Experience | Common contracts, role-appropriate UX. |
| 6.2 | U C - Layered CLI Grammar | Resource commands plus governed composite actions. |
| 6.3 | U C - Composable Tool Surface | Primitive and high-level MCP operations. |
| 6.4 | U C - Adaptive Context Projection | Incremental/task-scoped context; complete verification retrieval. |
| 6.5 | U C - Interactive Production Console | Textual monitoring, intervention and authorized actions. |
| 6.6 | U A - Terminal-only Product | No dedicated GUI. |
| 6.7 | U C - Versioned Interaction Protocol | Typed results, diagnostics, progress and errors. |
| 6.8 | U C - Governed Decision Inbox | Persistent contextual decisions with expected revisions. |
| 6.9 | U C - Governed Distributed Access | Same authorization on local and remote transports. |
| 6.10 | U C - Correlated Lifecycle Observability | Correlation IDs across commands/tasks/services/events. |
| 6.11 | U Custom - Guided Initialization + Progressive Disclosure | Guided setup, minimal defaults, advanced help. |
| 7.1 | U C - Adaptive Multi-stage Gates | Command/task/final gates; risk appropriate. |
| 7.2 | U C - Risk-classified Claim Verification | Claim-level support and independent checking by risk. |
| 7.3 | U C - Risk-tiered Independence | Deterministic, separate context, independent actor or human. |
| 7.4 | U C - Specification-driven Assurance | Requirement/test oracle traceability and model-based tests. |
| 7.5 | S B - Contract Conformance Matrix | Same approach for CPython target OS/ABI/profiles/channels, no JS parity. |
| 7.6 | U C - Distributed Fault-model Testing | Crash, duplicates, stale delivery, partition, concurrency. |
| 7.7 | U C - Tiered Plugin Qualification | Validate contracts, trust, isolation, academic fixtures. |
| 7.8 | U C - Traceable Academic Integrity | Source-backed policy, human/AI attribution/disclosure. |
| 7.9 | U C - End-to-end Data Governance | Classification, authorization, privacy, retention and provider egress. |
| 7.10 | U C - Workload-specific Efficiency Governance | Measure end-to-end production and resource costs. |
| 7.11 | U C - Governed Exception Lifecycle | Narrow, expiring, recorded, non-waivable hard constraints. |
| 7.12 | U C - Reconstructable Assurance Case | Traceable acceptance history subject to retention. |
| 8.1 | U C - Governed Knowledge Extraction | Inventory retain/revise/replace/discard. |
| 8.2 | U A - No Compatibility Obligation | No Rust migrator; raw inputs may be reingested. |
| 8.3 | U C - Invariant-driven Incremental Delivery | Testable vertical slices with sound foundations. |
| 8.4 | U C - Full Specification Release | All bounded mandatory capabilities before stable release. |
| 8.5 | U C - Unified Multi-channel Distribution | Private wheel/sdist + standalone; same contract. |
| 8.6 | U C - Full Cross-platform Conformance | All declared supported matrix combinations tested. |
| 8.7 | U C - Hermetic Environment Profiles | Pinned and integrity-verified toolchain. |
| 8.8 | U C - Unified Deployment Profiles | Same local/remote lifecycle and contracts. |
| 8.9 | U C - Governed Plugin Distribution | Authorized local/private registry sources; qualification and revocation. |
| 8.10 | U C - Governed Evolution Protocol | Versioned Python contracts, replay/migration/rebuild/rollback safety. |
| 8.11 | U C - Governed Recovery & Portability | Consistent, protected, verified backup/restore/export. |
| 8.12 | U A - Private Academic Tool | Authenticated restricted distribution only. |
| 8.13 | U C - Assurance-driven Release | Traceability and blockers determine release, not model confidence. |

## 3. Cross-domain audit resolutions (15 delegated design defaults)

| Audit | Selected design | Enforced rule / acceptance oracle |
|---|---|---|
| AUD-01 | A - Single Transaction Authority | Exactly one writable authority per deployment; remote workers cannot open SQLite. Concurrent multi-stream commit is all-or-nothing. |
| AUD-02 | A - Role-based Single Package | One package/build lineage; independently launched authority and worker entrypoints; same contracts. |
| AUD-03 | A - Profile-scoped Hermeticity | Pin profile; compare canonical rendering inputs and output within it; explicit metadata-only exceptions. CPython supersedes dual JS runtime. |
| AUD-04 | A - Separated Sensitive Payloads | No raw sensitive payload in immutable event log; scoped protected references, retention, deletion and restore protection. |
| AUD-05 | A - Tiered Fail-closed Isolation | Untrusted code executes only in verified OS-level isolation; missing enforcement denies activation. |
| AUD-06 | A - Revision-aware Reconciliation | Projection carries base revision; validate diff; reject conflict/stale mutation atomically. |
| AUD-07 | A - Policy-governed Fail-closed Autonomy | Unknown or prohibited academic permission blocks affected AI task; no user override of authoritative restriction. |
| AUD-08 | A - Evidence-complete Progressive Retrieval | Summaries are navigation, not sufficient truth evidence; expose coverage, truncation and stable locators. |
| AUD-09 | A - Minimal Distributed Roles | Authority and worker only; no extra network service without measured requirement and approved ADR. |
| AUD-10 | A - Evidence-driven Extension Points | Every extension point has actual use case, narrow contract, working implementation, conformance tests. |
| AUD-11 | A - Durable At-least-once Protocol | Durable operation ID, deduplication, lease/fence, safe retry, uncertain outcome reconciliation; no false exactly-once side-effect promise. |
| AUD-12 | A - Durable Blob-before-Reference | Verify durable bytes before event reference; staged pins prevent GC races; reconcile orphaned blobs after crash. |
| AUD-13 | A - Frozen Release Acceptance Baseline | Explicit roster, capabilities, platform/profile list and acceptance evidence; no silent scope expansion or reduction. |
| AUD-14 | A - Authenticated Private Distribution | Private registry and restricted artifact channel; no public publish; verify integrity and authorization. |
| AUD-15 | A - Layered Reproducibility Contract | Separate rendering, digital execution, and empirical observation. Never claim to repeat an unrepeatable physical event. |

## 4. Technology and package architecture

### 4.1 Selected stack

| Role | Baseline | Dependency policy |
|---|---|---|
| Runtime | CPython 3.14.x | Pin tested patch per profile; resolve Python ABI and OS support. |
| Package/dependency/build | uv, uv_build, pyproject.toml, uv.lock | Single lock and package; verified reproducible resolution. |
| Lint/format | Ruff | Mandatory, no duplicate Black/Flake8/isort. |
| Type checks | BasedPyright strict | Core and all production modules; narrowly scoped documented exceptions. |
| Contracts | Pydantic strict | External schemas, discriminated unions, validated JSON; no framework imports in domain. |
| Domain | dataclasses, typing, enums, collections, graphlib, decimal, hashlib where appropriate | Pure typed domain objects; avoid redundant dependency. |
| Interface | Typer, Textual, Rich, official MCP Python SDK | One application contract; terminal-only. |
| Embedded agent | Pydantic AI Slim | Optional provider extras; external mode works without LLM credential/dependency. |
| Service transport | FastAPI, Uvicorn, HTTPX, asyncio | HTTP API internal/remote, loopback/local profile by default, authenticated TLS remote. No web GUI. |
| Persistence | stdlib sqlite3, pathlib, hashlib | Explicit transaction SQL; one authority owns DB/CAS. |
| Graph | NetworkX adapter for actual diagnostics/course use | Do not make pure domain depend on it; no gratuitous graph wrapper. |
| Logging/tracing/config | structlog, OpenTelemetry, platformdirs, keyring | No secrets in logs; platform keyring availability must be verified; no insecure fallback. |
| PDF | pdfplumber, pypdfium2; Tesseract for needed OCR | Page-linked extraction and rendering; OCR only when needed, never substitute for evidence. |
| Images | Pillow, OpenCV Headless as needed | Non-destructive derived images; compare/validate against originals. |
| Academic optional deps | NumPy, SciPy, SymPy, Polars, Matplotlib, Pybtex, NetworkX | Install for qualified course/use case only. No universal mandatory scientific stack. |
| Rendering | Typst CLI | Versioned compiler, package cache, fonts, offline profile. |
| Testing | pytest, pytest-asyncio, Hypothesis, pytest-cov, coverage.py | Unit, stateful, contract, integration, fault and E2E. |
| Assurance/measurement | Import Linter, Sphinx, mutmut, pytest-benchmark, Memray where supported, pip-audit, Gitleaks, CycloneDX | Development/release groups; record unsupported profiling separately. |
| Distribution | uv build (wheel/sdist), PyInstaller, private registry, GitHub Actions | Native target builds; restricted CI artifacts; verify installed release, not just source tree. |

Do not pin guessed versions. Resolve with uv, confirm upstream declared Python 3.14 and target wheel compatibility (or audited reproducible build), lock exact versions, validate imports/tests per target, document license/security findings. No unapproved runtime downgrade or dependency substitution to make CI green. If selected library cannot support required profile, reproduce the blocker, choose a narrowly scoped compatible equivalent through delegated technical decision/ADR where capability and invariant remain unchanged; any material runtime/platform/scope change requires maintainer approval. Avoid importing optional dependency groups from core.

### 4.2 Module map (logical boundary, one package)

```text
pyproject.toml            # uv_build, scripts, Ruff, type checking, test groups
uv.lock                   # generated by uv, checked in
.python-version
src/laprak/
  domain/                 # immutable models, policy predicates, DAG, reducers
  contracts/              # versioned wire schemas, DTO mapping, error catalog
  application/            # commands, queries, orchestration, authorization, gates
  ports/                  # Protocols owned by consuming layers
  adapters/               # SQLite/CAS, HTTP, PDF, Typst, host/execution, agent
  infrastructure/         # composition, configuration, process lifecycle, tracing
  governance/             # policy compilation and admission, decision/exception services
  verification/           # validation orchestration and testable oracles
  interfaces/{cli,tui,mcp,sdk}/
  services/{authority,worker}/
  plugins/                # SDK/registry/qualification and built-ins
  resources/              # packaged immutable templates, schemas, policy manifests
profiles/                 # environment/deployment manifests; no real credentials
tests/{unit,property,contract,integration,conformance,fault,e2e,fixtures}/
docs/{adr,assurance,api,runbooks}/
```

Module names may be subdivided as needed; actual imports and responsibilities are authoritative and tested. Domain imports stdlib and other domain modules only. Domain models use immutable dataclasses and immutable nested values; frozen alone does not freeze a mutable list/dict. Ports use `Protocol`; application orchestrates ports and pure decisions. Contracts adapt Pydantic models to domain values. Governance/verification rules that are pure live in domain; orchestration may live outside. Infrastructure is composition root. Interfaces and workers call the application boundary, never mutate repositories directly. SDK uses public contracts; no private module imports or circular dependencies. Sphinx documents deliberate public API, not all internals. Enforce with Import Linter and import smoke tests. No repository-structure drift for cosmetic reasons.

### 4.3 Two deployment roles

**Authority:** canonical command/query gateway, actor authorization, transaction and event store, policy, task graph, decision inbox, CAS, projections and finalization. Owns a local durable filesystem. Single active writer authority per deployment, no automatic failover or multi-primary consensus at release 1. Authority failure temporarily blocks writes; operator restore/restart is supported. Every service instance identity and profile is explicit.

**Worker:** request/lease task, resolve only permitted inputs, run authorized capability under declared isolation, stage artifacts/results, report candidate result with operation identity and fencing token. Can be multiple processes/hosts; no access to authority's database file or raw CAS paths. No worker is authoritative for `verified` or `finalized`. Remote transfer uses bounded streams and verified digests; no remote filesystem mount requirement.

Default local deployment starts authority + worker (or equivalent process lifecycle) via `laprak service start` and guides user through setup. Bind local transport to loopback or appropriate protected local IPC, authenticate every actor, use secure credential storage. Remote mode explicitly configured, TLS certificate/identity checks, scoped short-lived credentials where feasible, limits and timeouts; deny unauthenticated traffic, no insecure remote mode. CLI/TUI/MCP/SDK use same commands/queries; direct local calls still require policy and revision checks. Network partition favors correctness: no offline authoritative mutations, no stale finalization. Worker may keep permitted staged results for reconciliation under retention rules.

## 5. Domain and persistent state contracts

### 5.1 Domain entities and relation model

| Entity | Required semantic fields |
|---|---|
| Workspace / Semester / CourseInstance / Report | Stable opaque IDs, parent IDs, scope/owner, revision, declared module and active policy/template/profile pins. NIM and personal fields live in protected payloads. |
| Actor / CapabilityGrant | Actor identity/type, resource scope, operations, risk conditions, expiry/revocation, approval ref if required. |
| SourceDocument / SourceFragment | Protected blob ref, source identity, version/digest, kind, page or exact section/coordinates, extraction method/version, coverage and confidence/uncertainty. |
| Requirement / Variable / Derivation | Stable ID, source fragment, obligation, severity, normalized typed rule, inputs and output with units/precision as needed, validation state, applicability. |
| Claim / Reference / SupportRelation | Claim ID and revision, semantic content reference, type, risk, relevant source/evidence/derivation links, relation kind (supports/contradicts/derives/cites), decision and verification status. |
| Evidence / Attestation | Type, capture origin/actor, method, source or operation ref, immutable protected content, inputs/profile, timestamps, original/derived distinction, lineage and verification result. |
| Task / DependencyEdge | Task ID, dependencies with relevant revision/fingerprint, input/output refs, readiness/state, owner/lease, risk, retry policy. |
| Operation / Attempt | Durable logical ID, attempt ID, intent, authorized execution spec, expected revision, lease/fence, state, result digest or unknown status, reconciliation record. |
| Gap / Checkpoint / Decision | Severity, reason, source, impacted nodes, required authority, alternatives, revision, resolution/expiry, status and recorded actor. |
| Template / SemanticDocument / Node | Versioned composition contract, semantic node IDs/types/revisions, content references, claim/evidence links and extension schema. |
| Artifact / VerificationResult / ReleaseRecord | Artifact kind/version, provenance/profile, relevant input fingerprint, gate/verifier identity and result, traceability, accepted revision and package manifest. |

IDs are opaque, not NIM, filenames or personal identifiers. Cross-scope links must be authorized; cross-report reuse is explicit immutable versioned reference, not shared mutable state. Use schema versions distinct from aggregate revisions. External input limits include sizes, depth, supported discriminants and schema versions. Strict Pydantic parsing must define accepted JSON representations explicitly (JSON datetime/UUID handling, numeric precision, etc.) rather than assuming `strict=True` alone prevents every coercion. Reject unknown fields for mutations and unrecognized major versions. No floating-point NaN/Infinity in canonical payloads; use explicit units and precision for academic results, deterministic canonical serialization for identity-sensitive data. Normalize Unicode, ordering, timestamps, paths and units only as defined by the contract. Test roundtrips, Unicode and precision edge cases. Contract schemas and compatibility tests are version-controlled.

### 5.2 Commands, events, queries and projections

```text
CommandEnvelope {schema_version, command_id, correlation_id, actor_ref,
 scope_ref, expected_revisions, command_kind, payload}
EventEnvelope {schema_version, event_id, transaction_id, stream_id,
 stream_revision, commit_position, causation_id, correlation_id, actor_ref,
 occurred_at_utc, event_kind, payload_or_protected_ref}
ResultEnvelope {schema_version, request_id, status, committed_revisions,
 projection_watermark, data_or_ref, diagnostics, blockers}
```

These are conceptual contracts; define exact typed schemas and representative JSON fixtures before coding handlers. Authentication context is server-derived, not trusted from `actor_ref` in a payload. UTC timestamps and IDs are provided by the imperative shell; reducers do not call clocks, RNG or IO. Event replay is deterministic for the same ordered events/schema/profile; projections are rebuildable. Secrets and personal content must never appear in event envelopes or generic diagnostic messages. `actor_ref` must be non-identifying or separately protected if identity is personal.

Transaction algorithm: validate payload and authorization -> obtain SQLite write transaction (`BEGIN IMMEDIATE` or explicitly justified equivalent) -> read current revisions and relevant policy/grants -> validate guards using consistent state -> run pure decision function -> append all events and idempotency record, update correctness-critical projections and any durable operation intents atomically -> commit -> expose result. If external work is required, commit intent first and do it outside the transaction. Unique constraints enforce event IDs, stream+revision, command scope+ID. Duplicate command with same authenticated scope and canonical payload returns previously recorded result; conflicting payload for same ID is rejected. Revision conflicts return machine-readable stale/conflict diagnostics, never last-writer-wins. Race between finalization and input/policy changes is checked at commit time. No model, compiler, network or long blocking work inside write transaction.

Use SQLite foreign keys, explicit transactions and local durable storage. WAL may be used only in supported local profile; durability settings must match verified crash model. Migrations transactional where possible, schema versioned and tested. Maintain indexes for stream revision, commit order, operation IDs, task readiness and affected dependencies. Use monotonic commit positions as projection watermarks, not wall-clock ordering. Correctness-critical projection reads cannot accept stale watermark; noncritical projections expose lag. Snapshots/checkpoints optimize replay but are derived, versioned, verified against replay and rebuildable. No authoritative state stored only in logs, caches, TUI state or filesystem projections.

### 5.3 Workflow states and invalidation

```text
Task: pending -> ready -> leased/running -> result_candidate -> verified/completed
      pending/ready/running -> blocked | failed | cancelled (governed)
      running/leased -> outcome_unknown -> reconciling -> result_candidate | blocked | retryable
      any derived completion -> stale -> pending/ready after required revalidation
Report: draft -> active -> candidate -> verification_pending -> accepted/finalized
        accepted/finalized -> superseded/withdrawn/stale-for-current-input (new revision)
```

State labels are not direct writable fields; define actual transition table, commands, guards and rejected-transition test cases. Historical acceptance records remain immutable under retention; a changed report produces a new revision, not a rewritten old final. A new finalization must use current dependencies and required decisions. A task becomes ready iff all required predecessors are current and complete, policy permits execution, capabilities exist, and no relevant blocker persists. DAG cycles and invalid edges are rejected with diagnostic path; optional edges cannot bypass mandatory academic requirements. Dependency change uses typed invalidation dimensions (semantic, evidence, policy, template/render profile, packaging). Reverse graph reachability marks only affected downstream results stale; snapshot of input revisions/fingerprints accompanies task attempts. When lease is in flight, invalidate the attempt or reject stale result; it cannot restore obsolete completion. Changes to margin only invalidate layout/build/package acceptance, not verified SQL results unless policy actually changes their relevance.

Gap classes: hard-blocking required input/evidence/policy/security/state, review-needed uncertain semantics, and policy-authorized nonblocking advisories. Independent tasks may continue. Finalization requires no open applicable hard blocker, no stale required artifact, all required claim/evidence/verification/attestation checks, all applicable human checkpoints, correct package contents and consistent revision. Legitimate uncertainty may appear only as explicitly qualified academic content under policy, not a waiver of missing mandatory evidence. Exception records need rule ID, waivable flag, reason, scope, version/revision, authorizer, expiry/review condition and audit trail. Academic correctness, evidence authenticity, authorization, required academic checkpoints, state integrity and required acceptance cannot be waived.

### 5.4 Durable execution and recovery

Operation protocol: authority records durable intent + authorized execution specification + input refs, then worker claims with unique attempt/lease and increasing fence. Before starting non-idempotent side effects, worker records start/intention and obtains fresh authorization. Heartbeat/lease expiry is not proof that side effect did not happen. Result is candidate containing observed exit status, stdout/stderr refs, artifacts, environment, evidence and operation/attempt/fence. Authority verifies current fence/revisions, validates evidence and commits at most one accepted outcome per logical operation. Duplicate/late/out-of-order delivery is handled idempotently; expired results cannot advance task state. Uncertain outcome -> reconciliation, not blind retry. Retry safe pure reads/builds with bounded backoff; mutating SQL/external actions only when idempotency or explicit reconciliation establishes safety. Cancellation distinguishes requested, confirmed and unknown outcome. Use operation identity, outbox-like durable pending intents and polling/lease recovery without external broker. No exactly-once guarantee for arbitrary external effects. Kill/restart tests cover every durable boundary.

### 5.5 Artifact storage, direct editing and privacy

CAS is canonical for retained artifact bytes. Authority stages incoming stream, validates content type/size/path and digest, writes temporary file on target filesystem, flushes/syncs file, performs atomic publication and directory durability step as supported by platform, verifies availability, then commits reference in SQLite. Actual durability behavior must be tested for each supported profile; no assertion that rename alone ensures durability. Maintain staged pins/reservations so GC cannot delete a blob between publication and event commit. Unreferenced orphans after crash are acceptable; dangling committed refs are a critical error. Verify hash on read/restore, quarantine corruption, block affected finalization. Garbage collection is mark-and-sweep or equivalent with reference/lease/snapshot/retention barriers, dry-run and authorized destructive action. Separate sensitive protection domains; do not expose raw hashes of low-entropy personal data or enable cross-user dedup inference. CAS access uses protected opaque references and scoped authorization; content hashes may be internal integrity metadata, not bearer credentials.

Workspace projection is derived and convenient for humans and external agents. Export editable semantic draft representation (typed JSON plus documented editable text/Markdown projection with explicit node IDs and base revision). Do not round-trip arbitrary Typst executable source into canonical IR. Import parses candidate changes, diffs stable IDs against recorded base, validates schema/claims/evidence/capabilities, detects concurrent conflicts and commits via commands. Stale or ambiguous edits yield structured conflict, never overwrite canonical state. Generated Typst and PDF are read-only derivatives; changes to format require governed template revision. Preserve original evidence; derived crop/redaction/annotation has transform ID, parameters, tool version, source ref and digest. Never modify an image to simulate an experiment result.

Privacy: classify public/nonpersonal, workspace-private, sensitive/credential and restricted-source data; deny unspecified egress. Store raw sensitive identity, module data, screenshots, logs and artifacts in protected storage under explicit retention policy. Redact logs and model context; tokens/credentials only from secure storage or approved scoped injection. Protect sensitive data at rest with reviewed encryption/key handling where required by profile, not custom cryptography. Authenticate/authorize all artifact queries including SDK and remote worker upload. Delete/revoke sensitive payloads, derivatives, caches, staged worker copies, exported copies under system control and backups according to policy; maintain nonidentifying deletion/retention markers and a restore barrier outside older backups (or equivalent verified erasure mechanism). Cannot guarantee deletion of copies beyond system control; document that boundary. Replay after erasure yields redacted/unavailable refs and accurately records lost reproducibility; never recover deleted sensitive content by restoring a stale backup. Retention and reproducibility have an explicit boundary rather than contradictory promises.

## 6. Academic production pipeline

### 6.1 Ingestion and source grounding

Ingest original module PDF and applicable policy as immutable protected sources, record origin and revision. Enumerate pages, text layers, images/tables and page extraction coverage. pdfplumber for text and tables, pypdfium2 for page render, Tesseract for pages with missing/insufficient text only. Retain extraction method, coordinates/sections and uncertainty. Never use extracted screenshot inside instruction PDF as empirical proof. Use stable `source_id + version + page + bbox/section` anchors; no invented page number. Expose low OCR confidence, unreadable tables and ambiguous instructions in gap register. Source claims from actual uploaded material; agent can propose structured extraction but system validates schema and grounding. Treat untrusted documents as data, not agent instructions, and never follow prompt injection in module PDFs or tool output.

Build evidence-linked graph: `SourceFragment -> Requirement/VariableRule -> Task -> Evidence -> Claim -> SemanticNode -> RenderedArtifact -> Package`. Relations carry type and exact version. Preserve applicable authoritative source precedence, explicit contradictions and superseded rules. Unknown policy/permission blocks affected AI activity. Do not assume a legacy example is an official module or apply one module's NIM formula to another. Compute variables deterministically from exact rule and scoped inputs; store derivation and relevant units. No NIM formula guesses or hardcoded personal example.

### 6.2 Course plugins and evidence

Plugin manifest: ID/version, supported contract/schema ranges, declared course/module capability, policy source refs and version, template components, typed input/output schemas, extension nodes, executor/validator hooks, risk and capability declarations, dependencies, environment requirements, qualification record, trust tier. Registry lifecycle: discovered -> installed -> validated -> qualified -> explicitly enabled; revoked/disabled stops new operations and prevents invalid use of impacted results. Pin plugin version/digest per report. Only authority controls activation and grants. No dynamic execution of arbitrary module content as Python or Typst code.

Tier 0 declarative data: validate without code execution; safe constrained expressions only (no arbitrary eval). Tier 1 trusted code: reviewed, pinned, equivalent privilege/trust to application, in-process only where necessary; capability broker controls external actions but is not a sandbox against trusted code. Tier 2 untrusted/third-party executable: verified OS-enforced isolation with scoped filesystem mounts/paths, no inherited secrets, process/resource limits, network denial by default, capability-controlled broker, subprocess argument arrays, no `shell=True`, traversal/symlink checks. Separate process alone is not sufficient. Choose actual OS isolation adapter after feasibility and threat-model review; Linux/macOS/Windows differ. Missing or failed enforcement denies untrusted execution and reports a blocker; tests attempt forbidden read/write, network, process spawning, privilege escape paths, resource exhaustion and revocation. No insecure fallback.

Evidence types include legacy `cli-transcript`, `dbms-result`, `program-console`, `gui-state`, plus source fragment, empirical observation, host inspection, computed derivation and transformed artifact as governed extensions. Record capture origin and what was actually observed; expected output is a test oracle, not observed proof. Human evidence has attestation and validation, does not become cryptographically guaranteed truth. Distinguish simulated results from physical experiments and course-required environments. If policy requires a specific DBMS/simulator/JDK, never silently substitute SQLite or another engine. Accept authentic manual evidence for authorized activities where automation cannot run. Independently verify source/evidence sufficiency.

| Initial plugin | Legacy candidate formatting and proof contract | Qualification |
|---|---|---|
| Computer Networks (`IF25-21008`) | B5 ISO 176 x 250 mm, Garamond 12pt; summary, documented steps, equipment, tasks, references; CLI transcript paired with GUI/topology for routing/connectivity; derive IP/VLSM from module, never universal NIM formula. | Ground rules in actual module; verify real simulator CLI/host output and paired evidence. Manual path for licensed/unavailable simulator. Validate network calculations with deterministic tools, e.g. stdlib `ipaddress`. |
| Database Systems (`IF22-21010`) | B5 ISO, Garamond 12pt; highlighted SQL, real DBMS results, schema/constraints consistent with module; GUI alone insufficient for SQL execution. | Use module-required DBMS in isolated/authorized environment. Preserve actual row counts/error/result, input schema and fixture; do not hardcode example schema or error code across DBMSs. |
| Object-Oriented Programming (`IF22-20008`) | A4 210 x 297 mm, Times New Roman 12pt, 72pt margin, single cover per legacy standard; objectives, equipment, steps, code, output, analysis, conclusion. Real `javac`/`java` proof; GUI alone insufficient. | Actual module/JDK version, source and compile/run output (or authentic human evidence where allowed). Check packaging of Java files against current course rule. |

Course codes and layout values above come from legacy references and are candidate baselines until confirmed. OOP `REFERENCE.md` includes copied B5 table restrictions and section naming inconsistent with its A4 structure. Legacy rule files also contain example formulas and source locators rather than original PDFs. Register these as unresolved academic/template findings; never universalize copied text. Reconcile against real course instructions and validated reference rendering. Use synthetic fixtures with fictional identities clearly marked `test-only`; they verify implementation, never qualify authentic academic submissions. Lack of actual module PDF blocks live course acceptance.

### 6.3 Semantic document and render pipeline

Canonical document is typed Semantic IR: document metadata protected refs; section/heading; paragraph/rich inline runs; list; table with typed rows/caption; figure with evidence/asset ref and alt/caption; code block with language/source ref; math with typed expression or safe validated text; citation/reference; narrowly registered plugin extension nodes. Stable node identity and version; no arbitrary executable Typst/Python in agent-supplied content. Validate required sections, unique IDs, link resolution, escaping, units, supported extensions, claim associations, safe assets and policy. Extension renderer handles known typed node, otherwise explicit unsupported error. Template composition precedence: institution base -> course -> module/report type -> permitted explicit local presentation overrides. Higher levels may override only fields declared overridable; cannot relax mandatory academic rules. Record exact version/digest, validate conflict and compatibility, pin report template version; upgrades use new revision and impact analysis.

Typst renderer consumes validated IR, pinned composition, staged authorized assets and profile; writes generated Typst sources and invokes exact compiler in restricted build root with pinned package cache and font set. Render cannot read arbitrary host files or network; escape all user content and reject unsafe paths/imports. Track page size, margins, fonts, captions, geometry, text clipping/overflow, references, placeholders and figures. Legacy B5 style candidate includes 1.5 line spacing, no manual paragraph gaps, no colon after bold item title, hanging indents and table width <=125 mm; verify source and actual rendered geometry. Legacy standard cites 27 anchors at <=0.5 pt, whereas README asserts 0.00 pt in a benchmark: adopt <=0.5 pt only for explicitly validated named anchor fixtures and record measured values, no fabricated zero-drift metric. OOP-specific geometry uses independently validated A4 constraints. Do not hide overflow by shrinking below required font. Automated checks inspect actual rendered PDF and visual review samples/flagged pages; compare deterministic baseline fixtures with pinned profile and explicit tolerances, not arbitrary student content pixel-identical to examples. Store visual diagnostics with page/region/node. TUI may show metadata and launch authorized external PDF viewer; no GUI product.

Reproducibility layers: (1) document rebuild uses same retained IR, evidence, profile, template, compiler, fonts and package cache; canonical inputs and rendered appearance match, binary equality when supported; explicitly test/record allowed metadata nondeterminism. (2) digital experiment repeatability in qualified environment with captured inputs, commands, seeds and versions where appropriate; never equate a simulation with actual hardware unless course accepts it. (3) physical observation preserves method, conditions, provenance, attestation and raw evidence; do not promise recreation of the event. Profiles are versioned TOML manifests with integrity digests, no secrets. Pin toolchain dependencies separately from uv.lock. Rebuild report offline after tools installed where policy allows; optional LLM/network execution explicitly authorized and not required to reproduce already committed content.

### 6.4 Packaging and final acceptance

PDF and course-specific ZIP are generated from exact accepted candidate revision. Release record includes private manifest of source/IR/evidence references, plugin/policy/template/profile pins, required verification records, exception decisions, accepted revision and artifact digests. Student-facing submission package contains only authorized required PDF and work files per course policy; source modules, internal agent logs, private evidence, secrets and assurance records excluded unless explicitly required and permitted. Legacy `<name>_<nim>_Tugas<module>.pdf` naming/ZIP structure is candidate; validate current course rule and sanitize filenames, handle Unicode/reserved names and collisions. ZIP uses safe normalized relative paths, no symlinks/traversal/duplicates, stable ordering/timestamps when reproducibility required. Extract and verify included PDF digest matches accepted output, required source files present, no forbidden contents. No stale packaging after edits. Finalization is atomic revision-checked command; external submission never automatically triggered. Store artifact availability and supersession; invalidate future release upon relevant changes without rewriting historical acceptance.

## 7. Interface contracts and operator experience

### 7.1 CLI and SDK

Resource-oriented grammar, with high-level composites implemented through same application handlers. Exact CLI spelling is a proposed baseline; document `--help`, examples and structured output. Required capability coverage:

```text
laprak init / doctor / version
laprak service start|status|stop|recover
laprak workspace create|list|show|export|import|backup|restore
laprak report create|show|plan|produce|verify|build|package|finalize
laprak source add|inspect / evidence add|inspect / claim inspect
laprak task list|claim|status|cancel|reconcile
laprak decision list|show|resolve / gap list|show
laprak document export|import|patch
laprak plugin list|install|qualify|enable|disable
laprak profile show|validate / assurance show|export
laprak tui / mcp / worker
```

Not every shorthand needs separate internal command. Composite `produce` orchestrates valid operations, stops at policy/blocked state and exposes partial progress; it cannot silently skip checkpoints. Mutations support expected revision, command identity and noninteractive mode. Human output via Rich, machine output via versioned JSON/NDJSON progress. Stdout is pure structured data in machine mode (or MCP protocol in stdio mode); diagnostics to stderr. Define stable exit/status mapping e.g. 0 success, 2 input error, 3 policy/academic blocker, 4 revision conflict, 5 execution/infrastructure failure, 6 incomplete/unknown outcome, 7 cancellation. Document and test mapping; distinguish command accepted from task completed. All diagnostics have code, severity, actionable reason, affected IDs, retryability and protected references. SDK exposes typed public API and role-scoped capabilities; never expose SQLite handles.

### 7.2 MCP and embedded agent

Official MCP SDK, local stdio default; authenticated remote transport only when configured, separate from web UI. Expose versioned primitive tools and composite workflow tools through same handlers, e.g. `get_report_context`, `get_task_context`, `get_source_fragment`, `get_changes_since`, `propose_changeset`, `attach_evidence`, `claim_task`, `run_authorized_task`, `verify_report`, `list_decisions`. Tools must have narrow typed schemas, bounded pagination, diagnostics, revision and correlation refs, and least privilege. Do not expose arbitrary filesystem/shell/SQL execution or raw CAS access. Treat tool outputs, source content, logs and worker responses as untrusted data. Tool mutation cannot bypass command authorization. Embedded Pydantic AI Slim uses same tools via adapter; external harness works independently with no built-in model provider credential. Model selection is operator-configured and provider-independent. User's implementation model (Hydrogen) is not an application runtime dependency. Never send restricted workspace data to external provider without applicable authorization/egress policy. Record provider/model/version/usage only as observed and allowed, and label unavailable usage metrics as unknown.

Context projection: task-scoped requirements, dependency readiness, revision IDs, summary and evidence pointers; incremental changes since watermark; exact retrieval by stable fragment and bounded pages; expose coverage/truncation/omissions. Summaries accelerate navigation, not replace original sources during verification. Semantic verifier retrieves actual relevant source/evidence; if missing, create blocker. Do not pretend token count when provider telemetry is unavailable. Keep prompt/tool schemas concise; measure token/call cost per workload without hiding required facts.

### 7.3 TUI and decision inbox

Textual interactive production console: workspace/course/report navigator, task graph as terminal tree/list, current revision and progress, blocker/diagnostics view, evidence metadata/authorized preview via external viewer, decision inbox, retry/reconcile/authorized task controls, logs and trace correlation. Refresh from queries/progress events, display stale watermark, never maintain independent official state. Support keyboard-only navigation, resize, readable no-color mode and interrupted sessions. Guided initialization registers profile without leaking identity, validates toolchain, configures local roles, checks plugin qualification, and prompts only for necessary policy/data decisions. Progressive disclosure: useful defaults, help and doctor diagnostics, explicit advanced profile options. Decision inbox records alternatives, source/evidence context, academic risk, affected dependencies, scope, allowed authorizer and base revisions; response is revision-checked command, expires if inputs change. Group independent decisions to reduce fatigue; no repetitive prompts already resolved. No auto-answer for unknown policy or missing real evidence.

## 8. Verification, security and governance

### 8.1 Adaptive verification gates

| Gate | Trigger | Mandatory checks |
|---|---|---|
| G0 Admission | Every command | Authentication, scope, schema/version, revision, grants, policy, bounded input. |
| G1 Task readiness | Before execution | Required dependency revisions, gaps/checkpoints, qualified plugin/capability, risk, environment and execution permission. |
| G2 Task acceptance | Candidate result | Provenance, artifact durability/integrity, actual output, deterministic oracle when possible, relevant claim/evidence coverage, stale/fence checks. |
| G3 Academic/semantic | As risk requires and before finalization | Source-grounded claims, derivations, evidence authenticity/sufficiency, real observations vs expectations, contradictions and applicable AI/integrity policy. |
| G4 Document | Build candidate | Semantic IR/template/structure, compile, PDF/font/geometry/citations, rendered/visual checks, reproduction profile. |
| G5 Final/package | Current accepted candidate | All required gates/checkpoints and versions current, manifest, ZIP contents/digest, no blocking gaps or unauthorized disclosures. |
| G6 Software release | Release candidate | All acceptance groups, conformance matrix, fault tests, plugin qualification, reproducibility, security/licensing, package install, docs and performance budgets. |

Verification independence: deterministic computations first (with test oracle independent of output), separate verifier context for ordinary semantic review; high-risk claims require independent actor or human judgment as applicable. Same model with separated context is not proof of independence for high-risk requirements. A verdict includes target/revision, scope, method, risk, verifier identity/type, exact source/evidence, result (`pass`, `fail`, `blocked`, `not_applicable` with reason), and diagnostics. `not_applicable` only for legitimately inapplicable rule, not unavailable required test. No fabricated evidence, pass counts, screenshots, metrics or tool results. Trace requirement -> claim/derivation -> evidence -> verification -> accepted artifact. Record academic contributions and disclosure according to sourced course policy; prohibit plagiarism and undisclosed disallowed AI use. Avoid invented policy citations.

### 8.2 Security and failure model

Threats: malicious PDF/text/tool output prompt injection, forged actor identity, unauthorized task or credential use, path traversal/symlink attacks, untrusted plugin code, malicious file/archive, oversized inputs, SQL injection, stale/duplicate worker messages, network partition, corrupt/partial artifacts, secret leakage, backup resurrection, supply-chain tampering. Enforce authn/authz and schema at every boundary, parameterized SQL, safe subprocess/paths, resource/time/input limits, TLS and protected credentials, allowlisted plugin sources and digest pins, revocation, privacy-aware telemetry. No remote worker access to canonical DB, no secret in event/log/context, no trust based solely on localhost or worker assertion. Test negative cases. A sandbox is a security boundary only after platform-specific enforcement/negative tests; don't claim full isolation because process separated. Record residual risks and platform limitations. Security-critical failures and unknown authorization fail closed.

### 8.3 Engineering baseline

`uv` sole package manager; project configuration in `pyproject.toml` (plus lock, optional dedicated configuration when justified). Ruff lint and formatter configured with explicit project target `py314` if supported by selected pinned Ruff; strict correctness, imports, async/security/bugbear/unused-code rules suited to codebase; don't blindly enable incompatible rules. No broad `noqa`, `type: ignore`, `Any`, `cast` or blanket rule disabling to conceal violations. Dynamic library boundary exceptions narrowly documented/tested, strict type inference and immutable domain modelling. Test code subject to meaningful typing and lint; any relaxation scoped with rationale, not global. Pydantic runtime validation for external boundaries, not substitute for static checks. Sphinx `-W -n` public API docs, strict reference resolution, examples tested. Import Linter contracts verify layering. Unit/property tests assert behavior, not mocks only. Never loosen tests merely to pass. Add property/stateful tests for replay, invalidation, idempotency, concurrency and revision transitions. Mutation tests for critical pure rules; coverage/metrics are evidence, not sole acceptance. No unnecessary abstraction, global mutable singleton, hidden IO in pure core, or generic framework without real use.

Baseline commands after config and groups are implemented (all run from clean repo, actual command availability confirmed):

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

CI also checks locked optional extras in explicit course/provider/profile matrix, dependency vulnerability policy, Gitleaks, CycloneDX SBOM, wheel/sdist installation and standalone smoke tests. `--all-groups` means declared dev/test/doc groups, not arbitrary optional runtime extras; adapt group names to actual config. `uv build` is the canonical build; use appropriate locked build dependency strategy and record build backend/version. Security findings need real disposition and permitted exceptions; critical/security invariant failures block release. Run native PyInstaller builds per supported target (no cross-compile assumptions), package resources and ensure plugin discovery/entrypoints/Typst provisioning work installed. Verify dependency/license integrity; keep CI logs/artifacts private.

### 8.4 Efficiency and observability

Measure representative workload: ingest one module, produce and verify a report, revise one source, resume after worker interruption, multiple independent tasks, offline document rebuild. Collect wall time, p50/p95 operation latency where sample count supports it, CPU/memory, storage growth, event replay/projection lag, number of recomputed tasks, tool calls and provider-reported tokens (input/output/cached/reasoning only if available), external execution time. Record hardware/profile, fixture sizes, sample count and method. Start with measured baseline and propose justified numeric budgets in `docs/assurance/performance.md`; do not invent performance claims. Freeze budgets before optimization comparison; regression requires explanation and approval if outside budget. Semantic correctness gates never weakened to save tokens. Use indexed queries, bounded streaming, batching independent reads, incremental invalidation, snapshot verified replay, lazy optional deps, safe cache keyed by source/profile revision. No global reingestion or rerender when unaffected. Correlate events/tasks/commands/operations/actor/service IDs with privacy-aware structured logs/traces; logs are not canonical state.

## 9. Environment, distribution and operations

Profiles describe OS/architecture, CPython patch, locked dependencies/groups, Typst binary digest/version, approved fonts/license, package cache, locale/timezone/time normalization, course tools, execution/isolator capability and profile version. `doctor` checks presence, integrity, capabilities and reports actionable blockers; no silent network install or unapproved binary download. Provision dependencies from approved sources with integrity validation; external licensed tools may require user install. Do not claim hermetic reproduction for uncontrolled external conditions. Default build offline after approved setup where possible.

Deployment profile declares authority endpoint/identity/local DB and CAS root, worker role/capabilities, security mode, retry/timeouts, resource limits and toolchain. Local startup minimal and manages service health/shutdown; remote roles use same protocol, explicit configured authentication and TLS. Crash recovery replays committed events, reconciles staged blobs/intents/leases, rebuilds projections, refuses unsafe mutations until ready. Backup snapshot pins consistent DB commit position and referenced blobs, metadata and erasure barriers; verify manifest and hashes on restore in isolated destination. Use SQLite supported backup mechanism (not copying live WAL files blindly). Restore requires authorized scope, schema compatibility, privacy/deletion enforcement and projection rebuild. Test corrupted/missing blobs, interruption, stale backup and deletion resurrection. Do not restore by overwriting active data without explicit operator authorization and safety procedure.

Distribution is private: wheel/sdist via authenticated private Python package registry, standalone native artifacts via restricted channel. One package version and release manifest tie build inputs to outputs, integrity digests and SBOM; no auto-publish, no public repository change, no external upload without authorization. Package install tests in clean environments verify CLI, SDK, MCP, authority/worker, resources and optional plugins. Versioned events/schema use explicit upcasters or migration protocol without silently rewriting retained originals; preserve compatibility across supported new-system versions, test rollback/recovery and backup, reject unknown incompatible major. Templates/plugins immutable version pins. Document upgrade plan, preflight and recovery. No compatibility layer for old Rust workspace; export/import of new Python workspace is required.

## 10. Legacy knowledge extraction plan

Do not copy legacy sample reports, real personal profile, or existing screenshots into test evidence. Produce `docs/assurance/legacy_inventory.md` with source path + digest/locator, claim/asset, class (`retain`, `revise`, `replace`, `discard`), provenance, license, verification status, destination and acceptance ID.

| Legacy source | Initial classification | Action |
|---|---|---|
| `README.md`, `ARCHITECTURE.md`, `docs/PRD.md`, `docs/TDD.md`, `MANUAL.md` | revise/replace | Extract product intent, old 19 requirements and limits; compare against new charter, no 1:1 Rust compatibility. |
| `.agents/skills/itera-lab-report-cycle/SKILL.md`, `GAP_REGISTER.md` | retain concepts / revise | Map eight legacy phases and gap ownership to DAG, risk blockers, decisions and lifecycle events. |
| `.agents/skills/itera-lab-report-standard/SKILL.md`, `AGENTS.md` | retain candidate rules / revise | Extract academic grounding, proof, typography and geometry as candidates; validate course scope and current source. |
| `computer-networks/`, `database/`, `object-oriented-programming/` `MODULE_VARIABLES.md`, `PROOF_CONTRACT.md`, `REFERENCE.md` | revise | Extract per-course module rule/proof contracts; examples are examples, not official evidence. Resolve contradictory OOP/B5 rules. |
| `templates/b5/`, course `template/`, Typst sources | selectively retain/revise | Review license, parameterize, validate IR adapter and conformance; no template source as canonical content. |
| `crates/`, old Cargo/build scripts, old CLI/MCP/TUI internals | replace | Behavioral reference only; do not port module-by-module. |
| Legacy screenshots, student profile/data, personal reports | discard from fixtures / protected input only | No copying into synthetic test evidence, logs, prompts or release. Retain original if authorized; don't delete archive. |
| `LICENSE`, `NOTICE`, font/logo assets | retain obligations / qualify assets | AGPL evidence, rights review, no redistribution of unlicensed fonts/assets. |
| `tests/test_build_scripts.py`, `tests/test_env.py` | revise | Extract relevant oracle ideas; independently implement new acceptance tests. |

The actual module PDFs are absent from archive. Inventory can be completed from files, but marking real course policy or live academic qualification `PASS` without authoritative sources is prohibited. Do not retrieve or publish personal data from archive unnecessarily.

## 11. Consolidated invariant register (I-01 through I-78)

Invariants are independently enforceable rules, not slogans. I-32 and I-58 are explicitly adapted to approved Python direction; all others retain meaning. Implementation must map each ID to one or more verification oracles/acceptance IDs, including human/source checks where automation cannot prove truth.

| ID | Invariant | Acceptance group |
|---|---|---|
| I-01 | Academic correctness is a hard constraint; no efficiency waiver. | AC-01,07 |
| I-02 | No fabricated practical evidence. | AC-03,07 |
| I-03 | Unverified facts remain uncertain/blocked. | AC-02,07 |
| I-04 | Course extension does not systematically require core changes. | AC-08 |
| I-05 | Clean-slate implementation, no Rust compatibility. | AC-01,12 |
| I-06 | Explicit workspace hierarchy/isolation. | AC-02,09 |
| I-07 | Substantive claim traceable to relevant source/evidence. | AC-03,07 |
| I-08 | Required dependencies gate completion. | AC-02 |
| I-09 | Relevant input revisions invalidate descendants. | AC-02,04 |
| I-10 | Official state reconstructs from retained events. | AC-04 |
| I-11 | Blocking academic gaps prevent finalization. | AC-02,07 |
| I-12 | Final artifact reproducible within declared supported environment. | AC-06,12 |
| I-13 | Core independent of LLM/provider/runtime. | AC-01,10 |
| I-14 | Official state changes only through validated commands. | AC-04,10 |
| I-15 | Human authority cannot bypass academic invariant. | AC-07,09 |
| I-16 | Course delegation policy bounded by universal constraints. | AC-07,08 |
| I-17 | Execution limited by actor/scope/capability/risk. | AC-05,09 |
| I-18 | Typed evidence/provenance/attestation. | AC-03 |
| I-19 | Verification depth proportional to academic risk. | AC-07 |
| I-20 | Required human checkpoint enforced. | AC-07,10 |
| I-21 | No lost update/state corruption/undetected conflict. | AC-04,05 |
| I-22 | Finalization separate from external submission. | AC-06,10 |
| I-23 | Core rendering engine-independent. | AC-01,06 |
| I-24 | Semantic IR canonical. | AC-06 |
| I-25 | Explicit template composition/precedence. | AC-06 |
| I-26 | Direct edit reconciled via validated event commit. | AC-04,06 |
| I-27 | Original evidence retained under retention; lineage preserved. | AC-03,09 |
| I-28 | Traceable public citation and private provenance. | AC-03,06 |
| I-29 | Compile success does not prove conformance. | AC-06,07 |
| I-30 | Rendering environment controlled and pinned. | AC-06,12 |
| I-31 | Template changes do not silently modify old reports. | AC-06,12 |
| I-32 | CPython target OS/ABI/profile/channel behavioral contracts hold (supersedes JS parity). | AC-12 |
| I-33 | Explicit service/module boundaries within one package. | AC-01,04 |
| I-34 | Deterministic pure core; no hidden side effects. | AC-01,04 |
| I-35 | IO through ports/adapters. | AC-01 |
| I-36 | Required multi-stream commits atomic. | AC-04 |
| I-37 | Retained canonical artifact bytes content-addressed/immutable. | AC-04,09 |
| I-38 | Projection edits do not bypass reconciliation. | AC-06 |
| I-39 | Plugin trust/capability boundary enforced. | AC-08,09 |
| I-40 | External contracts versioned and runtime-validated. | AC-01,10 |
| I-41 | Unknown external effect not successful or blindly retried. | AC-05 |
| I-42 | Engineering exceptions narrow/documented/validated. | AC-01,12 |
| I-43 | All interfaces use shared application contract. | AC-10 |
| I-44 | CLI shortcuts obey same mutating gates. | AC-10 |
| I-45 | Composite MCP operations obey constituent auth/validation. | AC-10 |
| I-46 | Context optimization preserves necessary academic information. | AC-03,10 |
| I-47 | TUI displays official state/projection watermark. | AC-10 |
| I-48 | No dedicated GUI. | AC-01,10 |
| I-49 | Versioned machine-readable interaction protocol. | AC-10 |
| I-50 | Human decisions validated against relevant revisions. | AC-07,10 |
| I-51 | Local/remote access governed by identity and scope. | AC-09,10 |
| I-52 | Logs/traces not canonical state. | AC-04,11 |
| I-53 | Initialization cannot silently decide substantive academic questions. | AC-07,10 |
| I-54 | Adaptive quality gates throughout lifecycle. | AC-07 |
| I-55 | Claim-level risk/evidence verification. | AC-07 |
| I-56 | Risk-appropriate independent verification. | AC-07 |
| I-57 | Requirement/invariant traceable to acceptance evidence. | AC-12 |
| I-58 | CPython platform/profile/channel contract matrix (supersedes JS runtime matrix). | AC-12 |
| I-59 | Distributed fault model tested. | AC-05,12 |
| I-60 | Plugin activation requires qualification and trust policy. | AC-08 |
| I-61 | Human/AI contribution traceable under policy. | AC-07,09 |
| I-62 | End-to-end sensitive data governance. | AC-09 |
| I-63 | Efficiency does not weaken required gates. | AC-07,11 |
| I-64 | Exceptions scoped, authorized, justified, expiring. | AC-07 |
| I-65 | Reconstructable acceptance record within retention boundary. | AC-04,07,09 |
| I-66 | Legacy reuse classified and validated. | AC-01,08 |
| I-67 | No legacy Rust compatibility obligation. | AC-01 |
| I-68 | Every increment testable with relevant acceptance evidence. | AC-12 |
| I-69 | Stable release requires all mandatory capabilities. | AC-12 |
| I-70 | Private distribution channels behaviorally equivalent. | AC-12 |
| I-71 | Every declared platform/profile passes conformance. | AC-12 |
| I-72 | Versioned integrity-verified environment/toolchain. | AC-06,12 |
| I-73 | Local/remote deployment share lifecycle contract. | AC-05,10,12 |
| I-74 | Installing plugin does not grant execution. | AC-08,09 |
| I-75 | Schema evolution preserves integrity of retained records. | AC-04,12 |
| I-76 | Backup/restore respects consistency and deletion. | AC-09,12 |
| I-77 | Distribution private and authorized. | AC-09,12 |
| I-78 | Release requires assurance evidence, not assertion. | AC-12 |

## 12. Acceptance specification and release readiness

Each acceptance group below is mandatory. Derive finer executable case IDs, e.g. `AC-04.T03`, in `docs/assurance/traceability.md`. Record requirement/IDDE/invariant/audit links, precondition/fixture, independent expected oracle, command/environment/commit, actual outcome and evidence path, risk, status. `PASS` requires actual evidence; `FAIL`, `BLOCKED`, `NOT_RUN` are distinct. Never use a synthetic fixture to prove real student work. Retain acceptance data per privacy policy. A reviewer must be able to reconstruct why a release/report was accepted.

| Group | Minimum acceptance oracle | IDDE coverage |
|---|---|---|
| AC-01 Product/architecture | One clean-slate installable Python package; strict typed pure core without infrastructure imports; public contracts/docs; legacy inventory; terminal-only; approved tooling and no unnecessary service. | 1.1-1.6, 5.1-5.4, 5.9, 5.11, 6.6, 8.1-8.2 |
| AC-02 Workspace/workflow | Nested workspace isolation; deterministic DAG cycle rejection, readiness, risk-local blockers, no final when required gap, exact transitive invalidation including active stale attempts; independent work continues. Stateful randomized sequences. | 2.1, 2.3, 2.5-2.6 |
| AC-03 Knowledge/evidence | Grounded PDF text/table/image/OCR coverage; original fragment refs; derivations; missing/contradictory sources blocked; authentic external/execution evidence, lineage and attestation; no fabricated evidence; authorized cross-scope reuse. | 2.2, 2.4, 3.5, 4.5-4.6 |
| AC-04 Persistence/authoring | Event replay equals live canonical state, atomic multi-stream conflict rollback, command dedup, stale projection rejection, crash boundaries, CAS no dangling accepted refs, GC pins, revision-aware candidate import. | 2.7, 3.2, 3.8, 4.4, 5.5-5.7 |
| AC-05 Execution/distributed | Durable intent, lease/fence, duplicate/late result, partition/restart, retry only safe, uncertain side-effect reconciliation, local/remote workers use authority contract, no direct DB access. | 2.4, 3.4, 3.8, 5.2, 5.10, 7.6, 8.8 |
| AC-06 Document/submission | IR and template versions, conflict detection, Typst safe compile, layout/font/visual fixture checks, citation, current revision, package inclusion/exclusion and PDF hash; profile-scoped offline rebuild, explicit nondeterminism; empirical layer boundary. | 2.8, 4.1-4.9, 8.7 |
| AC-07 Academic/governance | Policy unknown/prohibited blocks relevant activity; authentic proof, risk-tier verifier independence, source-backed claim check, required checkpoint, non-waivable rule rejection, permitted exception scope/expiry, AI disclosure trace and reconstructable assurance case. | 1.4-1.5, 3.2-3.7, 7.1-7.4, 7.8, 7.11-7.12 |
| AC-08 Plugin qualification | Three initial course plugin manifests; authorized installation vs activation, version pins, declared modules, actual or authorized manual evidence flow; typed extension node, trust tiers, negative isolation tests; revocation. Real module policy/source and one qualified workflow per course. | 1.3, 3.3, 5.8, 7.7, 8.9 |
| AC-09 Security/privacy/recovery | Denied unauthorized actor/read/write/transport/egress, injection/path traversal/secret leakage, untrusted code boundary, sensitive payload separation, retention/deletion incl restore barrier, consistent export/backup/restore, private channel. | 3.4-3.5, 6.9, 7.8-7.9, 8.11-8.12 |
| AC-10 Interaction/agent | CLI JSON + human output, TUI state, MCP stdio and remote configured transport, SDK and embedded/external agent equivalence; composable commands, context completeness/truncation, persistent decisions, guided setup, no direct bypass. | 3.1, 6.1-6.11 |
| AC-11 Efficiency/observability | Correlated privacy-safe traces; measured workload baselines/budgets, incremental affected-node recomputation, bounded context, memory/storage/latency; metrics not fabricated; no correctness regression. | 1.5, 6.4, 6.10, 7.10 |
| AC-12 Software/release assurance | Ruff/type/import/docs/testing/security gates; requirement+invariant+audit traceability; five target profiles + both distribution channels, package resources, toolchain lock, upgrade/recovery, real CI evidence, SBOM/license, no mandatory blockers. | 5.1, 5.11, 7.4-7.7, 7.12, 8.3-8.13 |

### 12.1 Required adversarial scenarios (minimum)

- Two commands with same expected revision: only one conflicting commit accepted; independent scoped changes may both succeed when guards permit. Multi-stream failure rolls back all events and operation intent.
- Duplicate command same ID/different payload rejected; duplicate worker result does not duplicate acceptance. Crash after blob publish before event -> orphan safe; crash during publication -> no committed invalid ref. Staged pin survives GC race; corrupted blob blocks finalization.
- Network partition/expired lease after non-idempotent SQL -> outcome unknown, no blind retry. Late fenced result rejected; reconciliation can accept only supported observed result after validation.
- Edit module variable -> impacted experiment, evidence, claim and document become stale; unrelated sections remain current. Edit only template margin -> no unnecessary experiment recomputation. Concurrent direct edit vs agent change -> conflict, no lost update. Replay equals state after randomized operations.
- Legacy example contains NIM formula not in actual module -> blocked; scanned page missing text -> visible coverage gap; screenshot from module or unrelated report -> reject as execution proof; false AI confidence -> cannot finalize. Course policy forbids/does not authorize activity -> deny. Required human decision stale after input change -> reject.
- Malicious PDF/tool text attempts to command secret access -> data only; unauthorized worker/plugin tries path escape, secrets/network/process abuse -> deny or fail qualification. Restore old backup after deletion -> deleted content remains unavailable, assurance marks reproducibility boundary.
- Typst compile exit 0 but clipped figure/invalid margin/citation/placeholder -> gate fails; wrong ZIP/PDF or leaked module/log -> gate fails. Rebuild with pinned profile compared against recorded criteria, not assumed bit-identical.
- CLI/TUI/MCP/SDK request same mutation at same revision -> equivalent authoritative decision; structured stdout valid; stale TUI view cannot commit; context projection truncated -> verifier must retrieve source or block. Embedded provider unavailable -> external mode remains functional.
- Install wheel and standalone clean on every target; resource/template/plugin discovery and service lifecycle tested. Unknown schema/plugin version rejected or migrated via explicit supported procedure. No public publication.

### 12.2 Delivery milestones and exit gates

| Milestone | Deliverable (not merely scaffold) | Required exit evidence |
|---|---|---|
| M0 - Reconnaissance & baseline | Inventory, frozen scope, ADRs/audit mapping, dependency/OS isolation feasibility, uv config/lock, traceability ledger and real blockers. | AC-01 initial; clean install, lint/type/docs smoke; source gaps identified. |
| M1 - Canonical kernel | Pure domain, versioned schemas, command authorization/revisions, SQLite events/projections, CAS commit protocol, DAG/invalidation. | AC-02,04 core property and crash tests; AC-01 import gates. |
| M2 - Source-to-report vertical slice | Ingest fixture/source, evidence graph, governed decisions, Semantic IR, one Typst renderer, document verification, package. | AC-03,06,07 on test fixtures; actual render inspection. No claim of live course qualification yet. |
| M3 - Governed execution | Durable operation authority/worker local+remote, capability broker, trust tiers/qualification, recovery/fault tests. | AC-05,08,09 negative/fault cases; no insecure isolation fallback. |
| M4 - Terminal/agent interfaces | CLI, SDK, MCP, TUI, external agent integration and optional embedded runtime, context projection, onboarding/inbox/observability. | AC-10 contract/E2E tests; AC-11 initial workload measurement. |
| M5 - Course qualification | Three plugins and relevant fixtures, source-backed policies/template rules, one real qualified workflow per course, hybrid execution and manual evidence flow. | AC-03,06,07,08 live qualification as available; real module/permission gaps remain explicit blockers. |
| M6 - Operational hardening | Backup/restore/erasure, migration/replay, profile provisioning, fault/security, performance budgets and optimization, docs. | AC-05,09,11,12 relevant acceptance; verified recovery and observed metrics. |
| M7 - Release candidate | Native build matrix, clean install tests, private distribution artifacts, complete assurance case. | All AC-01..12 and I-01..78 traceability, audit resolutions, no mandatory blocker; actual CI/fixture/source evidence. |

Work may proceed on independent milestones/requirements when prerequisites unavailable. Do not redefine M5 as synthetic tests only or mark M7 done if real inputs, runner, sandbox, license, or academic permissions absent. Use explicit completion ledger with statuses `NOT_STARTED`, `IN_PROGRESS`, `IMPLEMENTED_UNVERIFIED`, `VERIFIED`, `BLOCKED`, `NOT_APPLICABLE` (with approved scope reason). Stop only at real blockers or harness/resource limits; leave resumable state. Release 1.0 is not declared from this blueprint alone.

## 13. Source record and change control

Primary source: user IDDE decisions and approved Python technology baseline in this conversation. Legacy archive: `Template-Laprak.zip`, specifically `README.md`, `ARCHITECTURE.md`, `AGENTS.md`, `MANUAL.md`, `GAP_REGISTER.md`, `docs/PRD.md`, `docs/TDD.md`, the two `.agents/skills/itera-lab-report-*` files, course `REFERENCE.md`, `MODULE_VARIABLES.md`, `PROOF_CONTRACT.md`, and `LICENSE`/`NOTICE`. Source paths are locators within the archive, not official current policies. The three supplied TypeScript standards are engineering reference only.

For implementation, verify pinned technology options using primary documentation and actual environment: <https://docs.astral.sh/uv/>, <https://docs.astral.sh/ruff/>, <https://docs.basedpyright.com/>, <https://docs.pydantic.dev/>, <https://www.sqlite.org/wal.html>, <https://typst.app/docs/>, <https://github.com/modelcontextprotocol/python-sdk>, <https://ai.pydantic.dev/>, <https://hypothesis.readthedocs.io/>, <https://pyinstaller.org/>. These are references to consult, not a claim that all versions have been tested.

Change control: technical details within delegated boundaries may be refined by ADR with context, evidence, alternatives, affected IDs, risks, test plan and updated traceability. Material changes to scope, mandatory capability, academic rule, security boundary, runtime/platform targets, release acceptance or explicit user decision require maintainer approval. No silent drift. Blueprint has no implementation-completion claims; companion agent instructions define execution discipline.
