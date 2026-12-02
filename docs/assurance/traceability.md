# Requirements, Invariants, and Audit Traceability Matrix

Normative source: `LAPRAK_BLUEPRINT.md` (§2, §3, §11, §12).  
Status values: `NOT_STARTED`, `IN_PROGRESS`, `IMPLEMENTED_UNVERIFIED`, `VERIFIED`, `BLOCKED`, `NOT_APPLICABLE`.

## 1. Acceptance Group Catalog (`AC-01` through `AC-12`)

| Case ID | Group | Description & Independent Oracle | IDDE IDs | Invariants | AUD IDs | Target Milestone | Status |
|---|---|---|---|---|---|---|---|
| `AC-01.T01` | AC-01 | Single `itera-lab-report` (`itera_lab_report`) package installs cleanly under `uv_build` on CPython 3.14; CLI `version` & `doctor --json` execute real probes | 1.6, 5.1(S), 5.3, 5.11 | I-05, I-33, I-67 | AUD-02 | M0 | `VERIFIED` |
| `AC-01.T02` | AC-01 | Pure `itera_lab_report.domain` imports zero framework/persistence/network/LLM/IO modules (AST + Import Linter) | 5.4, 4.1, 3.1 | I-13, I-23, I-34, I-35 | AUD-02 | M0/M1 | `VERIFIED` |
| `AC-01.T03` | AC-01 | Terminal-only architecture: no GUI/web frontend, no Rust compat layer, minimal 2-role topology | 1.1-1.5, 5.2, 6.6, 8.1-8.2 | I-01, I-04, I-42, I-48, I-66 | AUD-09, AUD-13 | M0/M4 | `VERIFIED` |
| `AC-01.T04` | AC-01 | External contracts strict Pydantic (`extra="forbid"`, explicit versions) | 5.9 | I-40 | AUD-10 | M0/M1 | `VERIFIED` |
| `AC-02.T01` | AC-02 | Hierarchical workspace isolation (`Workspace -> Semester -> CourseInstance -> Report`) | 2.1 | I-06 | AUD-01 | M1 | `VERIFIED` |
| `AC-02.T02` | AC-02 | Deterministic DAG cycle rejection with diagnostic cycle path and readiness gating | 2.3 | I-08 | AUD-06 | M1 | `VERIFIED` |
| `AC-02.T03` | AC-02 | Typed invalidation (`semantic`, `evidence`, `policy`, `render`, `package`) invalidates affected descendants & active attempts without touching independent tasks | 2.5, 2.6 | I-03, I-09, I-11 | AUD-06 | M1 | `VERIFIED` |
| `AC-02.T04` | AC-02 | Hypothesis stateful property oracle verifies replay == live state & DAG invariants under randomized mutations | 2.3, 2.6, 7.4 | I-09, I-10, I-34 | AUD-01 | M1 | `VERIFIED` |
| `AC-03.T01` | AC-03 | Page-linked PDF ingestion (`pdfplumber` text/tables + `pypdfium2` render + OCR coverage gaps) & untrusted prompt-injection isolation | 2.2, 6.4 | I-07, I-46 | AUD-08 | M2 | `VERIFIED` |
| `AC-03.T02` | AC-03 | Deterministic derivations with units/precision and rejection of missing/contradictory sources or ungrounded NIM rules | 2.2, 2.4 | I-02, I-03, I-07 | AUD-07 | M2 | `VERIFIED` |
| `AC-03.T03` | AC-03 | Typed evidence & attestation provenance (`cli-transcript`, `dbms-result`, `program-console`, `gui-state`, etc.), non-destructive transform lineage, authorized cross-scope reuse | 2.4, 3.5, 4.5, 4.6 | I-02, I-18, I-27, I-28 | AUD-04, AUD-15 | M2 | `VERIFIED` |
| `AC-04.T01` | AC-04 | SQLite `BEGIN IMMEDIATE` atomic multi-stream commit, rollback on error, command idempotency/conflict rejection | 2.7, 3.2, 3.8, 5.5, 5.6 | I-10, I-14, I-21, I-36 | AUD-01 | M1 | `VERIFIED` |
| `AC-04.T02` | AC-04 | Blob-before-reference CAS protocol, staged GC pins, crash orphan tolerance, corruption quarantine | 5.7 | I-37 | AUD-12 | M1 | `VERIFIED` |
| `AC-04.T03` | AC-04 | Revision-aware workspace projection export & candidate import rejecting stale base or conflict | 4.4, 3.8 | I-26, I-38 | AUD-06 | M2 | `VERIFIED` |
| `AC-04.T04` | AC-04 | Versioned schema/event upcasters and replay equivalence after schema evolution & retention | 8.10, 7.12 | I-10, I-65, I-75 | AUD-04 | M6 | `VERIFIED` |
| `AC-05.T01` | AC-05 | Durable operation intent, attempt lease, monotonic fence token; reject expired/stale candidate results | 5.10, 3.4 | I-17, I-21 | AUD-11 | M3 | `VERIFIED` |
| `AC-05.T02` | AC-05 | Duplicate delivery, partition, crash before/after side effect, `outcome_unknown` reconciliation (never blind retry on mutating SQL) | 2.4, 5.10, 7.6 | I-41, I-59 | AUD-11 | M3 | `VERIFIED` |
| `AC-05.T03` | AC-05 | Authority and worker run as separate processes/transports (local loopback & authenticated TLS remote) without worker SQLite/CAS file access | 5.2, 8.8, 3.8 | I-33, I-73 | AUD-01, AUD-02, AUD-09 | M3 | `VERIFIED` |
| `AC-06.T01` | AC-06 | Canonical Semantic IR validation, template composition precedence, version pins, non-silent upgrade | 4.2, 4.3, 4.9 | I-23, I-24, I-25, I-31 | AUD-06 | M2 | `VERIFIED` |
| `AC-06.T02` | AC-06 | Typst safe escaping & restricted build root; compiled PDF verification of fonts, viewBox, geometry anchors (`<=0.5pt`), overflow, placeholders | 4.1, 4.7 | I-29, I-30 | AUD-03 | M2 | `VERIFIED` |
| `AC-06.T03` | AC-06 | Canonical ZIP package contents/exclusion/digest parity (`audit`), offline profile rebuild, empirical/digital/render layer separation | 2.8, 4.6, 4.8, 8.7 | I-12, I-22, I-28, I-30, I-72 | AUD-03, AUD-15 | M2 | `VERIFIED` |
| `AC-07.T01` | AC-07 | Unknown or prohibited academic policy fails closed; human authority cannot waive hard academic correctness | 3.2, 3.3, 3.7, 7.1, 7.11 | I-01, I-15, I-16, I-20, I-54, I-64 | AUD-07 | M2 | `VERIFIED` |
| `AC-07.T02` | AC-07 | Risk-classified claim verification & independent verifier requirement (deterministic first, independent actor/human for high risk) | 1.4, 1.5, 3.6, 7.2, 7.3, 7.4 | I-19, I-55, I-56 | AUD-07, AUD-08 | M2 | `VERIFIED` |
| `AC-07.T03` | AC-07 | Decision inbox revision-bound resolution, invalidation on input change, AI disclosure & reconstructable assurance record | 3.5, 7.8, 7.12 | I-50, I-53, I-61, I-65 | AUD-04, AUD-07 | M2/M4 | `VERIFIED` |
| `AC-08.T01` | AC-08 | Plugin manifest lifecycle (`discovered -> installed -> validated -> qualified -> enabled -> revoked`), installing != execution | 1.3, 5.8, 8.9 | I-04, I-39, I-60, I-74 | AUD-05, AUD-10 | M3 | `VERIFIED` |
| `AC-08.T02` | AC-08 | Tier-0/1/2 trust enforcement, capability broker, negative Linux `bwrap` isolation tests, fail-closed on unsupported OS | 5.8, 7.7 | I-39, I-60 | AUD-05 | M3 | `VERIFIED` |
| `AC-08.T03` | AC-08 | Three course plugins (`computer-networks`, `database`, `object-oriented-programming`): contract, extension nodes, authentic/manual proof & synthetic fixture tests | 1.2, 1.3, 3.3, 7.7, 8.1 | I-04, I-16, I-66 | AUD-10, AUD-13 | M5 | `VERIFIED` |
| `AC-08.T04` | AC-08 | Live course workflow qualification with real official module PDF & policy (currently blocked on external module PDFs) | 1.2, 7.7 | I-01, I-60 | AUD-07, AUD-13 | M5 | `BLOCKED` |
| `AC-09.T01` | AC-09 | Authn/authz enforcement across local & remote transports, scoped grants, secret egress denial, prompt injection treated as data | 3.4, 6.9, 7.9 | I-17, I-51, I-62 | AUD-04, AUD-05 | M3/M6 | `VERIFIED` |
| `AC-09.T02` | AC-09 | Path traversal, symlink escape, archive slip, SQL injection, oversized payload rejection | 7.9 | I-06, I-37, I-62 | AUD-04, AUD-12 | M3/M6 | `VERIFIED` |
| `AC-09.T03` | AC-09 | Sensitive payload separation, policy erasure, backup consistency + restore barrier preventing deleted payload resurrection | 3.5, 7.8, 8.11, 8.12 | I-27, I-62, I-65, I-76, I-77 | AUD-04, AUD-14 | M6 | `VERIFIED` |
| `AC-10.T01` | AC-10 | CLI resource + composite (`produce`) grammar, machine JSON stdout / stderr separation, stable exit codes | 6.1, 6.2, 6.7 | I-43, I-44, I-49 | AUD-02 | M4 | `VERIFIED` |
| `AC-10.T02` | AC-10 | Textual TUI keyboard navigation, resize, stale watermark display, decision inbox, no official state bypass | 6.5, 6.6, 6.8, 6.11 | I-43, I-47, I-48, I-50, I-53 | AUD-06 | M4 | `VERIFIED` |
| `AC-10.T03` | AC-10 | Official MCP stdio & secure remote tools, adaptive context projection (coverage/truncation/incremental changes), external mode without LLM credentials, optional Pydantic AI Slim adapter | 3.1, 6.3, 6.4, 6.9 | I-13, I-43, I-45, I-46, I-51 | AUD-08 | M4 | `VERIFIED` |
| `AC-10.T04` | AC-10 | Typed public SDK equivalence with CLI/MCP/TUI at same revision | 6.1, 6.7 | I-40, I-43, I-49 | AUD-01 | M4 | `VERIFIED` |
| `AC-11.T01` | AC-11 | Privacy-safe correlated structured logging/OpenTelemetry traces (correlation IDs, zero secrets/PII, logs != canonical state) | 6.10 | I-52 | AUD-04 | M4/M6 | `VERIFIED` |
| `AC-11.T02` | AC-11 | Measured workload baselines & budgets (ingest, produce, verify, revise, resume, parallel, offline rebuild) without gate weakening | 1.5, 6.4, 7.10 | I-01, I-63 | AUD-03 | M4/M6 | `VERIFIED` |
| `AC-12.T01` | AC-12 | Full quality gates (`uv lock --check`, `ruff`, `basedpyright`, `lint-imports`, `pytest`, `sphinx-build -W -n`, `pip-audit`, `uv build`, CycloneDX SBOM, mutmut) | 5.11, 7.4, 8.3, 8.13 | I-42, I-57, I-68, I-78 | AUD-13 | M0-M7 | `VERIFIED` |
| `AC-12.T02` | AC-12 | Clean-environment wheel/sdist & PyInstaller standalone install smoke tests on `linux-x86_64`, private distribution checks | 7.5(S), 8.4, 8.5, 8.12 | I-32, I-58, I-69, I-70, I-72, I-77 | AUD-14 | M7 | `VERIFIED` |
| `AC-12.T03` | AC-12 | Cross-platform target matrix (`linux-aarch64`, `macos-x86_64`, `macos-arm64`, `windows-x86_64`) verification | 7.5(S), 8.6 | I-32, I-58, I-71 | AUD-13 | M7 | `BLOCKED` |

## 2. Invariant Index (`I-01` through `I-78`)

| Invariant | Primary Case(s) | Invariant | Primary Case(s) | Invariant | Primary Case(s) |
|---|---|---|---|---|---|
| `I-01` | `AC-01.T03`, `AC-07.T01`, `AC-11.T02` | `I-27` | `AC-03.T03`, `AC-09.T03` | `I-53` | `AC-07.T03`, `AC-10.T02` |
| `I-02` | `AC-03.T02`, `AC-03.T03` | `I-28` | `AC-03.T03`, `AC-06.T03` | `I-54` | `AC-07.T01` |
| `I-03` | `AC-02.T03`, `AC-03.T02` | `I-29` | `AC-06.T02` | `I-55` | `AC-07.T02` |
| `I-04` | `AC-01.T03`, `AC-08.T03` | `I-30` | `AC-06.T02`, `AC-06.T03` | `I-56` | `AC-07.T02` |
| `I-05` | `AC-01.T01` | `I-31` | `AC-06.T01` | `I-57` | `AC-12.T01` |
| `I-06` | `AC-02.T01`, `AC-09.T02` | `I-32` | `AC-12.T02`, `AC-12.T03` | `I-58` | `AC-12.T02`, `AC-12.T03` |
| `I-07` | `AC-03.T01`, `AC-03.T02` | `I-33` | `AC-01.T01`, `AC-05.T03` | `I-59` | `AC-05.T02`, `AC-12.T01` |
| `I-08` | `AC-02.T02` | `I-34` | `AC-01.T02`, `AC-02.T04` | `I-60` | `AC-08.T01`, `AC-08.T02`, `AC-08.T04` |
| `I-09` | `AC-02.T03`, `AC-02.T04` | `I-35` | `AC-01.T02` | `I-61` | `AC-07.T03` |
| `I-10` | `AC-02.T04`, `AC-04.T01`, `AC-04.T04` | `I-36` | `AC-04.T01` | `I-62` | `AC-09.T01`, `AC-09.T02`, `AC-09.T03` |
| `I-11` | `AC-02.T03` | `I-37` | `AC-04.T02`, `AC-09.T02` | `I-63` | `AC-11.T02` |
| `I-12` | `AC-06.T03` | `I-38` | `AC-04.T03` | `I-64` | `AC-07.T01` |
| `I-13` | `AC-01.T02`, `AC-10.T03` | `I-39` | `AC-08.T01`, `AC-08.T02` | `I-65` | `AC-04.T04`, `AC-07.T03`, `AC-09.T03` |
| `I-14` | `AC-04.T01` | `I-40` | `AC-01.T04`, `AC-10.T04` | `I-66` | `AC-01.T03`, `AC-08.T03` |
| `I-15` | `AC-07.T01` | `I-41` | `AC-05.T02` | `I-67` | `AC-01.T01` |
| `I-16` | `AC-07.T01`, `AC-08.T03` | `I-42` | `AC-01.T03`, `AC-12.T01` | `I-68` | `AC-12.T01` |
| `I-17` | `AC-05.T01`, `AC-09.T01` | `I-43` | `AC-10.T01`, `AC-10.T02`, `AC-10.T03`, `AC-10.T04` | `I-69` | `AC-12.T02` |
| `I-18` | `AC-03.T03` | `I-44` | `AC-10.T01` | `I-70` | `AC-12.T02` |
| `I-19` | `AC-07.T02` | `I-45` | `AC-10.T03` | `I-71` | `AC-12.T03` |
| `I-20` | `AC-07.T01` | `I-46` | `AC-03.T01`, `AC-10.T03` | `I-72` | `AC-06.T03`, `AC-12.T02` |
| `I-21` | `AC-04.T01`, `AC-05.T01` | `I-47` | `AC-10.T02` | `I-73` | `AC-05.T03` |
| `I-22` | `AC-06.T03` | `I-48` | `AC-01.T03`, `AC-10.T02` | `I-74` | `AC-08.T01` |
| `I-23` | `AC-01.T02`, `AC-06.T01` | `I-49` | `AC-10.T01`, `AC-10.T04` | `I-75` | `AC-04.T04` |
| `I-24` | `AC-06.T01` | `I-50` | `AC-07.T03`, `AC-10.T02` | `I-76` | `AC-09.T03` |
| `I-25` | `AC-06.T01` | `I-51` | `AC-09.T01`, `AC-10.T03` | `I-77` | `AC-09.T03`, `AC-12.T02` |
| `I-26` | `AC-04.T03` | `I-52` | `AC-11.T01` | `I-78` | `AC-12.T01` |

## 3. Audit Resolutions Index (`AUD-01` through `AUD-15`)

| AUD ID | ADR / Mechanism | Primary Case(s) |
|---|---|---|
| `AUD-01` | `ADR-0001` (Single writable authority, `BEGIN IMMEDIATE`) | `AC-02.T01`, `AC-02.T04`, `AC-04.T01`, `AC-05.T03`, `AC-10.T04` |
| `AUD-02` | `ADR-0001` (Single `itera_lab_report` package, role entrypoints) | `AC-01.T01`, `AC-01.T02`, `AC-05.T03`, `AC-10.T01` |
| `AUD-03` | `ADR-0005` (Profile-scoped hermeticity, CPython 3.14) | `AC-06.T02`, `AC-06.T03`, `AC-11.T02` |
| `AUD-04` | `ADR-0002` (Protected payload separation, erasure barrier) | `AC-03.T03`, `AC-04.T04`, `AC-07.T03`, `AC-09.T01`, `AC-09.T02`, `AC-09.T03`, `AC-11.T01` |
| `AUD-05` | `ADR-0003` (Tiered fail-closed isolation via Linux `bwrap`) | `AC-08.T01`, `AC-08.T02`, `AC-09.T01` |
| `AUD-06` | Revision-aware projection reconciliation & DAG invalidation | `AC-02.T02`, `AC-02.T03`, `AC-04.T03`, `AC-06.T01`, `AC-10.T02` |
| `AUD-07` | Fail-closed autonomy on unknown/prohibited academic policy | `AC-03.T02`, `AC-07.T01`, `AC-07.T02`, `AC-07.T03`, `AC-08.T04` |
| `AUD-08` | Evidence-complete progressive retrieval (coverage/truncation/anchors) | `AC-03.T01`, `AC-07.T02`, `AC-10.T03` |
| `AUD-09` | Authority + Worker only (no extra broker/DB server) | `AC-01.T03`, `AC-05.T03` |
| `AUD-10` | Evidence-driven extension points with conformance tests | `AC-01.T04`, `AC-08.T01`, `AC-08.T03` |
| `AUD-11` | `ADR-0004` (Durable intent, lease/fence, uncertain reconciliation) | `AC-05.T01`, `AC-05.T02` |
| `AUD-12` | `ADR-0002` (Blob-before-reference, staged pins) | `AC-04.T02`, `AC-09.T02` |
| `AUD-13` | Frozen release acceptance baseline | `AC-01.T03`, `AC-08.T03`, `AC-08.T04`, `AC-12.T01`, `AC-12.T03` |
| `AUD-14` | Private authenticated distribution only | `AC-09.T03`, `AC-12.T02` |
| `AUD-15` | Layered reproducibility (render / digital / empirical) | `AC-03.T03`, `AC-06.T03` |
