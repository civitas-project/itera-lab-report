# itera-lab-report Operator and Maintainer Manual

Reference manual for `itera-lab-report` `0.1.0a1` (CPython `>=3.14,<3.15`, `AGPL-3.0-only`).

## Navigation Map

| Role or Task | Section | Scope |
| :--- | :--- | :--- |
| New operator | [Part 1: Quickstart and Host Probes](#part-1-quickstart-and-host-probes) | Architecture model, host checks, first PDF/ZIP build |
| Student or course author | [Part 2: Course Plugins and Templates](#part-2-course-plugins-and-templates) | Built-in course plugins, B5/A4 layouts, PDF ingestion |
| Administrator or agent integrator | [Part 3: Services, TUI, MCP, and Recovery](#part-3-services-tui-mcp-and-recovery) | Authority HTTP/TLS, Decision Inbox, backups, CAS recovery, MCP |
| Systems developer | [Part 4: Storage and Verification Internals](#part-4-storage-and-verification-internals) | SQLite event store, CAS pins, worker fencing, PDF/SVG gates |
| Reference lookup | [Part 5: Reference Tables](#part-5-reference-tables) | CLI command grammar, MCP tools, exit codes, quality gates |

---

## Part 1: Quickstart and Host Probes

### 1. Execution Flow

All mutations in `itera-lab-report` pass through one transactional Authority (`AuthorityService` and `AuthorityRuntime`):

```text
[CLI / TUI / MCP / SDK]
          |  (CommandRequest + expected_revisions)
          v
[Authority SQLite + CAS] --(OperationIntent + fence_token)--> [Worker + bwrap Sandbox]
          |                                                             |
          +<-----------(Candidate Outcome + Provenance)-----------------+
          |
          v
[Typst --root] -> [PdfSvgDocumentVerifier] -> [DeterministicZipPackager] -> dist/<id>.zip
```

No CLI flag, TUI keybinding, or MCP tool modifies the canonical SQLite database or CAS directory outside Authority transactions. Every command validates `expected_revisions` and returns a typed `ResultEnvelope` mapped to a deterministic `ExitCode`.

### 2. Runnable Quickstart

```bash
# Sync locked dependencies
uv sync --locked --all-groups

# Check host version, Typst, SQLite, bubblewrap, and keyring status
uv run --locked itera-lab-report version --json
uv run --locked itera-lab-report doctor --json

# Initialize SQLite + CAS authority store under .itera-lab-report
uv run --locked itera-lab-report init --workspace-id ws_main --json

# Create semester, course, and lab report records
uv run --locked itera-lab-report workspace semester-add --workspace-id ws_main --semester-id sem_2026_1 --label "2026-1" --expected-ws-rev 1 --json
uv run --locked itera-lab-report workspace course-add --semester-id sem_2026_1 --course-id crs_db --course-key database --academic-policy allowed --json
uv run --locked itera-lab-report report create --course-id crs_db --report-id mod8_rep --module-id mod8 --json

# Compile verified PDF + ZIP bundle with explicit cover metadata
uv run --locked itera-lab-report produce \
  --report-id mod8_rep \
  --title "DML Lanjut: UPDATE dan DELETE" \
  --student-name "Nama Mahasiswa" \
  --student-nim "123140000" \
  --assistant "Asisten Praktikum" \
  --json
```

### 3. Host Readiness (`itera-lab-report doctor`)

`itera-lab-report doctor --json` probes required and optional host tools via `HostSystemProbe`:

- Required runtime components (`runtime.cpython` `3.14.x`, `persistence.sqlite`, `toolchain.uv`, and `toolchain.typst`) cause `EXECUTION_FAILURE` (exit code `5`) when absent.
- Security checks verify live `bwrap --unshare-all --cap-drop ALL --clearenv` isolation (`security.isolation.tier2`) and fail closed when `keyring.backends.fail.Keyring` is active (`security.keyring`).
- Optional capability probes report `PASS` or `WARN` readiness for `ocr.tesseract`, `pdf.pdftotext`, `course.oop.javac`, and `diagrams.plantuml`.

---

## Part 2: Course Plugins and Templates

### 1. Built-In Course Plugins

`itera-lab-report plugin list --json` inspects the three built-in manifests in `src/itera_lab_report/plugins/builtins/`:

| Plugin ID | Course Key | Isolation Tier | Paper | Automated Capabilities | External Requirements |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `itera_lab_report.course.computer_networks` | `computer-networks` | `tier_0_native` | ISO B5 (`176x250mm`) | `verify_vlsm` subnet containment, overlap checks, host capacity, and OSPF wildcard verification via `ipaddress` | Simulator captures (such as Packet Tracer) use authorized manual evidence |
| `itera_lab_report.course.database` | `database` | `tier_1_isolated` | ISO B5 (`176x250mm`) | `verify_sql` static forbidden-statement filtering plus isolated SQLite schema/query execution in `bwrap` | Live institutional MariaDB or PostgreSQL execution uses manual or configured host access |
| `itera_lab_report.course.object_oriented_programming` | `object-oriented-programming` | `tier_1_isolated` | ISO A4 (`210x297mm`) | `compile_run_java` (`javac`/`java` in `bwrap`), `render_uml_svg` offline SVG generator, root `.java` ZIP packaging | Requires host OpenJDK `>=17`; human inspection verifies visual UML clarity |

### 2. Typst Templates (`src/itera_lab_report/resources/templates/`)

- `b5.typ` defines the shared ISO B5 layout (`176mm x 250mm`, `25.4mm` margins, Garamond/Liberation Serif `12pt` body prose with `leading: 0.75em` and `spacing: 0.75em`, centered `18pt` bold H1 headings, cover title banner with `top-edge: "bounds"` and `bottom-edge: "bounds"`, `0.90em` proportional inline monospace, and `par(justify: false, leading: 0.55em)` inside tables).
- `a4.typ` provides the ISO A4 layout for Object-Oriented Programming (`72.89pt` top margin, `72pt` side/bottom margins, `0.90em` inline monospace, and `output-figure` / `comparison-table` helpers).
- Distributed wheels exclude proprietary fonts and institutional PNG logos; pass explicit host `font_dirs` and cleared local image paths when rendering institutional reports.

### 3. PDF Source Ingestion

Extract page-linked text and tables from module PDFs via `PdfPlumberPyPdfiumIngestor`:

```bash
uv run --locked itera-lab-report source ingest-pdf ./modul.pdf --source-id mod_08 --version 1.0.0 --json
```

Pages yielding fewer than 25 extracted characters attempt OCR via `pytesseract` when `tesseract` is installed, or populate `low_coverage_pages` and `ocr_unavailable_pages`. Extracted fragments carry `untrusted_data_only=True` so PDF content never triggers unprivileged actions or template injections.

---

## Part 3: Services, TUI, MCP, and Recovery

### 1. Authority Service Lifecycle and TLS

Check projection watermark consistency with event replay:

```bash
uv run --locked itera-lab-report service status --json
```

Start the FastAPI Authority HTTP(S) server:

```bash
# Local loopback only (development and local workers)
uv run --locked itera-lab-report service start --host 127.0.0.1 --port 8765

# Non-loopback binds require TLS certificates and fail closed otherwise
uv run --locked itera-lab-report service start --host 0.0.0.0 --port 8443 --tls-cert cert.pem --tls-key key.pem
```

### 2. Recovery, Lease Sweeps, and CAS Garbage Collection

Rebuild projections from the append-only SQLite `events` table, expire stale worker leases, and inspect or apply pin-aware CAS cleanup:

```bash
uv run --locked itera-lab-report service recover --json
uv run --locked itera-lab-report service recover --apply-gc --json
```

### 3. Online Backup and Erasure-Safe Restore

Create an online SQLite and CAS snapshot excluding erased `ProtectedRef` payloads:

```bash
uv run --locked itera-lab-report service backup ./backups/snap_01 --json
```

Restore checks every SHA-256 entry in `backup_manifest.json` while preserving host `erasure_barriers` and `proj_erased_refs` so restored snapshots never resurrect erased PII:

```bash
uv run --locked itera-lab-report service restore ./backups/snap_01 --json
```

### 4. Textual Operator Console (`itera-lab-report tui`)

Launch the keyboard-driven TUI to monitor tasks, triage Decision Inbox items, and inspect gaps:

```bash
uv run --locked itera-lab-report tui --report-id mod8_rep
```

Console keybindings (`IteraLabReportOperatorApp`):

| Key | Action |
| :--- | :--- |
| `1`, `2`, `3` | Switch between `Tasks & Gates`, `Decision Inbox`, and `Gaps & Blockers` tabs |
| `r` | Reload canonical overview and clear `[STALE WATERMARK]` warnings after background revisions |
| `a` | Approve the highlighted Decision Inbox row using its primary option at captured `base_revisions` |
| `d` | Reject or take the secondary option for the highlighted Decision Inbox row |
| `t` | Switch between high-contrast dark and light themes ([DESIGN.md](DESIGN.md)) |
| `x` | Dismiss the docked status alert banner |
| `q` | Quit the operator console |

Approving a stale decision behind an advancing projection watermark fails cleanly with `REVISION_CONFLICT`.

### 5. Official MCP Server (`itera-lab-report mcp`)

Serve Authority-governed workflow tools over stdio or TLS-guarded HTTP:

```bash
uv run --locked itera-lab-report mcp stdio
uv run --locked itera-lab-report mcp http --host 127.0.0.1 --port 8765
```

Registered MCP tools (`create_itera_lab_report_mcp_server`):

1. `itera_lab_report_get_report_overview`: bounded summary containing coverage ratio, open gaps, pending decisions, tasks, watermark, and `changes_since_position` deltas.
2. `itera_lab_report_list_tasks`: ordered DAG tasks and readiness states.
3. `itera_lab_report_list_gaps`: recorded academic, evidence, and execution gaps.
4. `itera_lab_report_list_decisions`: pending and resolved Decision Inbox entries with `base_revisions`.
5. `itera_lab_report_record_gap`: record an explicit gap against a report.
6. `itera_lab_report_open_decision`: open a revision-anchored decision prompt.
7. `itera_lab_report_submit_command`: submit any strict `CommandRequest` (`CommandKind`) subject to identical policy and revision checks.

---

## Part 4: Storage and Verification Internals

### 1. Event Store and Projections

`SQLiteEventStore` enables `FOREIGN KEYS = ON` and serializes writes inside `BEGIN IMMEDIATE` transactions. Each command checks `(scope_ref, command_id)` deduplication in `command_dedup`, validates `expected_revisions`, appends events to `events`, updates relational tables (`proj_reports`, `proj_tasks`, `proj_gaps`, `proj_decisions`, `proj_evidences`, `proj_operations`), and advances `projection_watermark`. `UpcasterRegistry` lazily transforms prior minor event schemas during replay without mutating stored rows.

### 2. Content-Addressed Storage and Erasure Barriers

`CasProtectedStore` partitions objects by content SHA-256 across `public`, `workspace`, `sensitive`, and `restricted` domains. Publication streams bytes to temporary staging storage, verifies SHA-256, calls `fsync` on file and parent directory, records an expiring `cas_pins` lease, commits the SQLite event referencing `ProtectedRef`, and releases the pin. `erase_payload` removes underlying bytes when unreferenced and writes permanent `erasure_barriers`.

### 3. Durable Intents and Worker Fencing

When Authority records an `OperationIntent`, workers claim a unique `attempt_id` with a strictly monotonic `fence_token`. Expired leases sweep to `outcome_unknown` and `reconciling` rather than retrying non-idempotent side effects blindly. Stale or superseded completion callbacks reject cleanly with `REVISION_CONFLICT`.

### 4. Multi-Layer Document and Archive Verification

`TypstRendererAdapter` writes only inside an ephemeral `build_root` invoked via `typst compile --root`, rejecting traversal paths. `PdfSvgDocumentVerifier` audits:

- SVG `viewBox` dimensions matching ISO B5 or A4 geometry within `1.5pt` per page.
- Page-1 cover anchor deviations (`expected_anchors_p1`) within declared tolerances.
- Raster bitmap readability via `pypdfium2` on the first and last pages.
- Embedded font families, margin overflow bounds (`pdfplumber`), and forbidden placeholder strings (`[REAL DATA`, `000000000`, `Operator Output`, and dummy headings).

`DeterministicZipPackager` normalizes ZIP metadata, verifies SHA-256 PDF parity, and blocks leaked workspace or private paths.

---

## Part 5: Reference Tables

### CLI Command Tree (`itera-lab-report`)

| Command Group | Subcommands | Primary Function |
| :--- | :--- | :--- |
| Root (`itera-lab-report`) | `version`, `doctor`, `init`, `produce`, `tui` | Diagnostics, initialization, composite PDF/ZIP build, interactive TUI |
| `service` | `status`, `recover`, `backup`, `restore`, `start` | Authority projection checks, rebuild/GC, erasure-safe backup/restore, HTTP(S) server |
| `workspace` | `create`, `semester-add`, `course-add` | Scope setup and academic policy binding (`allowed`, `unknown`, `prohibited`) |
| `report` | `create`, `status`, `transition` | Report creation, coverage status, lifecycle state transitions |
| `task` | `add`, `refresh` | Task DAG node registration and dependency readiness refresh |
| `gap` | `record` | Record hard blocker, review-needed, or advisory gaps |
| `decision` | `open`, `resolve` | Open and resolve revision-pinned Decision Inbox entries |
| `source` | `ingest-pdf` | Page-linked PDF extraction and OCR readiness probe |
| `plugin` | `list` | Inspect built-in course plugins and capabilities |
| `profile` | `doctor` | Host readiness diagnostics alias |
| `mcp` | `stdio`, `http` | Official MCP SDK servers (`http` enforces TLS off loopback) |

### Deterministic Exit Codes (`itera_lab_report.domain.errors.ExitCode`)

| Exit Code | Enum Name | Mapped Condition |
| :---: | :--- | :--- |
| `0` | `SUCCESS` | Command accepted or verification passed |
| `2` | `INPUT_ERROR` | Validation failure, schema mismatch, missing resource (`NOT_FOUND`) |
| `3` | `POLICY_BLOCKER` | `POLICY_BLOCKER`, `UNAUTHORIZED`, `FINALIZATION_BLOCKED`, `SECURITY_ERROR`, unresolved blocker |
| `4` | `REVISION_CONFLICT` | Stale `expected_revisions` or expired worker `fence_token` |
| `5` | `EXECUTION_FAILURE` | Missing required tool (`typst`, `bwrap`), render failure, runtime error |
| `6` | `UNKNOWN_OUTCOME` | Interrupted non-idempotent side effect pending reconciliation |
| `7` | `CANCELLED` | Operator or system cancellation |

### Quality Gates (`itera_lab_report.governance.gates.GateKind`)

| Gate | Stage | Enforced Checks |
| :--- | :--- | :--- |
| `G0` | `G0_ADMISSION` | Schema validation, grant expiration, platform and plugin hash admission |
| `G1` | `G1_READINESS` | Acyclic task DAG verification and upstream dependency readiness |
| `G2` | `G2_ACCEPTANCE` | Fenced attempt completion and non-idempotent reconciliation checks |
| `G3` | `G3_SEMANTIC` | Academic policy check (`ALLOWED`), claim-evidence-source grounding, contradiction screening |
| `G4` | `G4_DOCUMENT` | `SemanticDocument` checks and `PdfSvgDocumentVerifier` geometry/font/placeholder pass |
| `G5` | `G5_FINAL_PACKAGE` | Zero open hard gaps, zero pending high-risk decisions, ZIP PDF parity, and privacy exclusion check |
| `G6` | `G6_RELEASE` | Target platform compatibility and external blocker accounting ([conformance_matrix.md](docs/assurance/conformance_matrix.md), [blockers.md](docs/assurance/blockers.md)) |
