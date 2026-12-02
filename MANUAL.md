# itera-lab-report Manual: Architecture, Operations, and Reference

<!-- @gov:MANUAL-HEADER -->
> **Framework:** Diátaxis (Tutorials, How-Tos, Explanations, Reference) + Progressive Disclosure (ISO/IEC/IEEE 26514:2022)
> **Package:** `itera-lab-report` (`itera_lab_report`) `0.1.0a1` (CPython 3.14, `AGPL-3.0-only`)
> **Audience:** Students/Operators, Course Plugin Maintainers, MCP Agent Integrators, Auditors

---

## Reader Navigation Map

| Role / Task | Destination | Focus |
| :--- | :--- | :--- |
| **First-Time Operator** | [Part I: Onboarding & Quickstart](#part-i-onboarding-mental-model-and-5-minute-quickstart) | Environment probes, workspace setup, first verified PDF/ZIP |
| **Student / Course Author** | [Part II: Course Workflows & Templates](#part-ii-course-workflows-and-typst-template-cookbook) | CN/DB/OOP plugin contracts, B5/A4 layout rules, manual evidence |
| **Administrator / Agent Integrator** | [Part III: CLI, TUI, MCP & Runbooks](#part-iii-cli-tui-mcp-and-recovery-runbooks) | Authority HTTP/TLS, Decision Inbox, backups, CAS recovery, MCP |
| **Systems Engineer** | [Part IV: Storage, Concurrency & Pipeline Internals](#part-iv-architecture-storage-and-pipeline-internals) | SQLite event sourcing, CAS pins, fenced worker leases, verification |
| **Auditor / Tool Maintainer** | [Part V: Technical Reference Appendix](#part-v-technical-reference-appendix) | Complete CLI grammar, MCP tools, exit codes, gates, open blockers |

---

## Part I: Onboarding, Mental Model, and 5-Minute Quickstart

### 1. Core Mental Model

Every state change in `itera-lab-report` moves through one transactional Authority (`AuthorityService` / `AuthorityRuntime`):

```text
[CLI / TUI / MCP / SDK]
          │  (CommandRequest + expected_revisions)
          ▼
[Authority SQLite + CAS] ──(OperationIntent + fence_token)──▶ [Worker + bwrap Sandbox]
          │                                                             │
          ◀────────────(Candidate Outcome + Provenance)─────────────────┘
          │
          ▼
[Typst --root] ─▶ [PdfSvgDocumentVerifier] ─▶ [DeterministicZipPackager] ─▶ dist/<id>.zip
```

No CLI flag, TUI action, or external MCP agent edits the canonical SQLite database or CAS directory directly. Every actor submits revision-checked commands and receives typed `ResultEnvelope` outcomes plus deterministic `ExitCode` statuses.

### 2. Five-Minute Runnable Quickstart

```bash
# 1. Sync locked workspace dependencies
uv sync --locked --all-groups

# 2. Inspect host runtime, Typst, SQLite, bubblewrap, and keyring readiness
uv run --locked itera-lab-report version --json
uv run --locked itera-lab-report doctor --json

# 3. Initialize SQLite + CAS store under local .itera-lab-report directory
uv run --locked itera-lab-report init --workspace-id ws_main --json

# 4. Create semester, course, and lab report hierarchy
uv run --locked itera-lab-report workspace semester-add --workspace-id ws_main --semester-id sem_2026_1 --label "2026-1" --expected-ws-rev 1 --json
uv run --locked itera-lab-report workspace course-add --semester-id sem_2026_1 --course-id crs_db --course-key database --academic-policy allowed --json
uv run --locked itera-lab-report report create --course-id crs_db --report-id mod8_rep --module-id mod8 --json

# 5. Compile verified PDF + ZIP output with explicit student cover metadata
uv run --locked itera-lab-report produce \
  --report-id mod8_rep \
  --title "DML Lanjut: UPDATE dan DELETE" \
  --student-name "Nama Mahasiswa" \
  --student-nim "123140000" \
  --assistant "Asisten Praktikum" \
  --json
```

### 3. Host Diagnostics Interpretation (`itera-lab-report doctor`)

`itera-lab-report doctor --json` probes required and optional host tools through `HostSystemProbe`:
- Required local tools (`runtime.cpython` `3.14.x`, `persistence.sqlite`, `toolchain.uv`, and `toolchain.typst` `typst 0.15.1`) exit with `EXECUTION_FAILURE` (`5`) if absent.
- Security and optional checks verify live `bwrap --unshare-all --cap-drop ALL --clearenv` (`security.isolation.tier2`), warn and fail closed when `keyring.backends.fail.Keyring` is active (`security.keyring`), and report `PASS` or `WARN` readiness for `ocr.tesseract`, `pdf.pdftotext`, `course.oop.javac`, and `diagrams.plantuml`.

---

## Part II: Course Workflows and Typst Template Cookbook

### 1. Built-In Course Plugin Roster

`itera-lab-report plugin list --json` enumerates three verified candidate plugins from `src/itera_lab_report/plugins/builtins/`:

| Plugin ID | Course Key | Tier | Paper | Verified Automated Capabilities | External / Manual Dependency |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `itera_lab_report.course.computer_networks` | `computer-networks` | `tier_0_native` | ISO B5 (`176x250mm`) | `verify_vlsm` subnet containment, overlap check, host capacity, OSPF wildcard verification via `ipaddress` | Cisco Packet Tracer simulator captures require manual evidence (`BLK-SIMULATOR-PT`) |
| `itera_lab_report.course.database` | `database` | `tier_1_isolated` | ISO B5 (`176x250mm`) | `verify_sql` static forbidden-statement screen + isolated SQLite schema/query execution inside `bwrap` | Live institutional MariaDB/PostgreSQL server queries use manual/authorized evidence |
| `itera_lab_report.course.object_oriented_programming` | `object-oriented-programming` | `tier_1_isolated` | ISO A4 (`210x297mm`) | `compile_run_java` (`javac`/`java` inside `bwrap`), `render_uml_svg` offline SVG generator, root `.java` ZIP bundling | Requires host OpenJDK `>=17`; visual inspections still validate diagram legibility |

### 2. B5 & A4 Template Standards (`src/itera_lab_report/resources/templates/`)

- Shared ISO B5 template (`b5.typ`) serves `computer-networks` and `database` courses with `25.4mm` (`72pt`) margins, Garamond/Liberation Serif `12pt` body prose (`leading: 0.75em`, `spacing: 0.75em`), centered `18pt` bold H1 headings, symmetric cover title banner (`top-edge: "bounds", bottom-edge: "bounds"`), proportional inline monospace (`0.90em` scaling cleanly inside `8.5pt` summary boxes and `12pt` prose), and left-aligned tables (`par(justify: false, leading: 0.55em)`).
- ISO A4 OOP template (`a4.typ`) sets `210x297mm` page geometry, `72.89pt` top / `72pt` side-bottom margins, proportional `0.90em` inline monospace, and `output-figure` / `comparison-table` helpers.
- Published wheels exclude third-party proprietary fonts and institutional PNG logos (`NOTICE`), so pass explicit host font directories (`font_dirs`) and cleared asset paths when rendering institutional reports locally.

### 3. PDF Source Ingestion & Prompt-Injection Isolation

Extract page-linked source fragments from module PDFs via `PdfPlumberPyPdfiumIngestor`:

```bash
uv run --locked itera-lab-report source ingest-pdf ./modul.pdf --source-id mod_08 --version 1.0.0 --json
```

Pages with `< 25` extracted characters trigger OCR fallback (`pytesseract`) if `tesseract` is available, or flag `low_coverage_pages` and `ocr_unavailable_pages` explicitly. Every fragment sets `untrusted_data_only=True` so instructions embedded inside PDF text cannot escalate privileges or trigger shell actions.

---

## Part III: CLI, TUI, MCP, and Recovery Runbooks

### 1. Authority Service Lifecycle & Remote TLS Security

Check projection watermark consistency with event replay:

```bash
uv run --locked itera-lab-report service status --json
```

Start the FastAPI Authority HTTP(S) server:

```bash
# Local loopback only (development / local worker)
uv run --locked itera-lab-report service start --host 127.0.0.1 --port 8765

# Remote interface requires explicit TLS certificate and private key (fails closed otherwise)
uv run --locked itera-lab-report service start --host 0.0.0.0 --port 8443 --tls-cert cert.pem --tls-key key.pem
```

### 2. Projection Recovery, Lease Sweep, and CAS Garbage Collection

Rebuild relational projections from the append-only SQLite `events` table, expire stale worker leases, and dry-run or apply pin-aware CAS GC:

```bash
uv run --locked itera-lab-report service recover --json
uv run --locked itera-lab-report service recover --apply-gc --json
```

### 3. Consistent Online Backup & Erasure-Safe Restore

Create an online SQLite + CAS snapshot excluding erased `ProtectedRef` objects:

```bash
uv run --locked itera-lab-report service backup ./backups/snap_01 --json
```

Restore verifying every SHA-256 digest in `backup_manifest.json` while preserving host `erasure_barriers` and `proj_erased_refs` so restored snapshots never resurrect previously deleted PII:

```bash
uv run --locked itera-lab-report service restore ./backups/snap_01 --json
```

### 4. Textual Operator Console (`itera-lab-report tui`)

Launch the keyboard-driven operator TUI for monitoring tasks, resolving Decision Inbox entries, and viewing gaps:

```bash
uv run --locked itera-lab-report tui --report-id mod8_rep
```

Keybindings (`IteraLabReportOperatorApp`):
- `1`, `2`, `3`: Switch among `Tasks & Gates`, `Decision Inbox`, and `Gaps & Blockers` tabs.
- `r`: Reload canonical overview and clear `[STALE WATERMARK]` warnings after background revisions advance.
- `a` / `d`: Resolve the highlighted row in `Decision Inbox` with its primary (`opts[0]`) or secondary/reject (`opts[1]`) option at its captured `base_revisions`.
- `t`: Toggle between high-contrast dark and light themes (`DESIGN.md`).
- `x`: Clear status alert banner.
- `q`: Exit console.

Stale approvals made behind an advancing projection watermark return `REVISION_CONFLICT` cleanly without overwriting state.

### 5. Official MCP Server (`itera-lab-report mcp`)

Expose Authority-governed workflow tools to external agents over stdio or TLS-guarded HTTP:

```bash
uv run --locked itera-lab-report mcp stdio
uv run --locked itera-lab-report mcp http --host 127.0.0.1 --port 8765
```

Registered MCP tools (`create_itera_lab_report_mcp_server`):
1. `itera_lab_report_get_report_overview`: Budget-bounded summary with coverage ratio, open gaps, pending decisions, tasks, watermark, and incremental event deltas (`changes_since_position`).
2. `itera_lab_report_list_tasks`: Ordered DAG task states and readiness markers.
3. `itera_lab_report_list_gaps`: Tracked academic, evidence, and execution gaps.
4. `itera_lab_report_list_decisions`: Pending and resolved Decision Inbox entries with `base_revisions`.
5. `itera_lab_report_record_gap`: Persist an explicit gap against a report.
6. `itera_lab_report_open_decision`: Open a revision-anchored decision prompt.
7. `itera_lab_report_submit_command`: Submit any strict `CommandRequest` (`CommandKind`) subject to identical policy and revision checks.

---

## Part IV: Architecture, Storage, and Pipeline Internals

### 1. Transactional Event Store & Projection Replay

`SQLiteEventStore` enforces `FOREIGN KEYS = ON` and serializes mutations inside explicit `BEGIN IMMEDIATE` transactions. Every command atomically checks `(scope_ref, command_id)` deduplication in `command_dedup`, validates `expected_revisions`, appends events to `events`, updates relational projections (`proj_reports`, `proj_tasks`, `proj_gaps`, `proj_decisions`, `proj_evidences`, `proj_operations`), and advances `projection_watermark`. `UpcasterRegistry` lazily upgrades prior minor event schemas during replay without rewriting stored rows.

### 2. CAS Blob-Before-Reference & Erasure Protocol

`CasProtectedStore` stores artifact bytes by content SHA-256 partitioned across `public`, `workspace`, `sensitive`, and `restricted` domains (`ADR-0002`). Staging streams bytes to temporary storage, verifies SHA-256, `fsync`s file and directory, records an expiring `cas_pins` lease, commits the SQLite event referencing `ProtectedRef`, and releases the pin. `erase_payload` deletes underlying bytes when unreferenced across active domains and writes permanent `erasure_barriers`.

### 3. Durable Worker Intents & Fencing (`ADR-0004`)

When Authority issues an `OperationIntent`, workers claim a unique `attempt_id` carrying a strictly monotonic `fence_token`. Expired leases sweep to `outcome_unknown` / `reconciling`; non-idempotent side effects never undergo blind automatic retries. Stale or superseded completion callbacks fail closed with `REVISION_CONFLICT`.

### 4. Multi-Layer PDF, SVG, and Archive Gates

`TypstRendererAdapter` writes only inside an ephemeral `build_root` invoked with `typst compile --root`, rejecting path escapes. `PdfSvgDocumentVerifier` checks:
- Exact SVG `viewBox` dimensions matching ISO B5 or A4 within `1.5pt` per page.
- Page-1 cover anchor deviations (`expected_anchors_p1`) within declared tolerances.
- Raster bitmap rendering via `pypdfium2` (`first` and `last` pages).
- Required embedded font families, margin overflow bounds (`pdfplumber`), and forbidden placeholders (`[REAL DATA`, `000000000`, `Operator Output`, and template dummy headings).
Finally, `DeterministicZipPackager` normalizes ZIP timestamps/permissions and verifies SHA-256 PDF parity and zero leaked internal paths.

---

## Part V: Technical Reference Appendix

### Appendix A: CLI Command Tree (`itera-lab-report`)

| Command Group | Subcommands | Primary Function |
| :--- | :--- | :--- |
| Root (`itera-lab-report`) | `version`, `doctor`, `init`, `produce`, `tui` | System diagnostics, store initialization, composite build, interactive TUI |
| `service` | `status`, `recover`, `backup`, `restore`, `start` | Authority projection health, rebuild/GC, erasure-safe backup/restore, HTTP(S) server |
| `workspace` | `create`, `semester-add`, `course-add` | Scope creation and academic policy binding (`allowed`, `unknown`, `prohibited`) |
| `report` | `create`, `status`, `transition` | Report initialization, coverage summary, lifecycle transitions |
| `task` | `add`, `refresh` | Task DAG node registration and dependency readiness refresh |
| `gap` | `record` | Record hard/soft/warning academic, evidence, or execution gaps |
| `decision` | `open`, `resolve` | Open and resolve revision-pinned Decision Inbox items |
| `source` | `ingest-pdf` | Page-linked PDF text/table extraction and OCR coverage probe |
| `plugin` | `list` | Inspect built-in course plugin manifests and declared capabilities |
| `profile` | `doctor` | Alias for host environment readiness probe |
| `mcp` | `stdio`, `http` | Official MCP SDK transports (`http` enforces TLS off loopback) |

### Appendix B: Deterministic Exit Codes (`itera_lab_report.domain.errors.ExitCode`)

| Exit Code | Enum Name | Mapped Domain Errors |
| :---: | :--- | :--- |
| `0` | `SUCCESS` | Command accepted or verification passed |
| `2` | `INPUT_ERROR` | Validation error, schema mismatch, missing resource (`NOT_FOUND`) |
| `3` | `POLICY_BLOCKER` | `POLICY_BLOCKER`, `UNAUTHORIZED`, `FINALIZATION_BLOCKED`, `SECURITY_ERROR`, unresolved blocker |
| `4` | `REVISION_CONFLICT` | Stale `expected_revisions` or expired worker `fence_token` |
| `5` | `EXECUTION_FAILURE` | Missing required tool (`typst`, `bwrap`), render failure, runtime failure |
| `6` | `UNKNOWN_OUTCOME` | Interrupted non-idempotent side effect pending reconciliation |
| `7` | `CANCELLED` | Operator/system cancellation |

### Appendix C: Multi-Stage Verification Gates (`itera_lab_report.governance.gates.GateKind`)

| Gate | Stage | Enforced Checks |
| :--- | :--- | :--- |
| `G0` | `G0_ADMISSION` | Schema validation, grant expiration, platform/hash plugin admission |
| `G1` | `G1_READINESS` | Acyclic task DAG verification and upstream dependency readiness |
| `G2` | `G2_ACCEPTANCE` | Fenced attempt completion and non-idempotent reconciliation checks |
| `G3` | `G3_SEMANTIC` | Academic policy guard (`ALLOWED`), claim-evidence-source grounding, contradiction check |
| `G4` | `G4_DOCUMENT` | `SemanticDocument` validation + `PdfSvgDocumentVerifier` geometry/font/placeholder pass |
| `G5` | `G5_FINAL_PACKAGE` | Open hard gaps == 0, pending high-risk decisions == 0, ZIP PDF digest & privacy pass |
| `G6` | `G6_RELEASE` | Full acceptance traceability & platform matrix sign-off ([docs/assurance/traceability.md](docs/assurance/traceability.md)) |

### Appendix D: Assurance Index & Known Blockers

Recorded acceptance groups (`AC-01`..`AC-12`), invariants (`I-01`..`I-78`), audit resolutions (`AUD-01`..`AUD-15`), legacy provenance, and hardware benchmarks live in:
- [docs/assurance/traceability.md](docs/assurance/traceability.md)
- [docs/assurance/conformance_matrix.md](docs/assurance/conformance_matrix.md)
- [docs/assurance/blockers.md](docs/assurance/blockers.md)
- [docs/assurance/completion_ledger.md](docs/assurance/completion_ledger.md)
- [docs/assurance/legacy_inventory.md](docs/assurance/legacy_inventory.md)
- [docs/assurance/performance.md](docs/assurance/performance.md)
- [docs/assurance/sbom.cdx.json](docs/assurance/sbom.cdx.json)
