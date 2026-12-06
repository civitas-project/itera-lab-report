# ITERA Lab Report — Model-Independent Remediation Closure Directive

**Baseline audit:** `4f1ea9daa93c248f9d247c5febe8ad0039a53372`  
**Input:** current working tree, `temp.md` (§§1–19), `REMEDIATION_LEDGER.md`, and this document.  
**Status on entry:** `PARTIALLY_VERIFIED — NOT_COMPLETE`.

## 0. Mission and authority

Continue the existing remediation. Do not restart it or discard valid work. This directive supplements `temp.md`, especially §§8.1, 10, 12, 13, 15, 16, and 17. It supplies the missing original audit-ID crosswalk, explicit residual defects, and measurable closure criteria. Where a prior ledger marks an invariant RESOLVED but the new evidence contradicts it, reopen it. Preserve the original audit ID, even if implementation details have changed. No commits, pushes, PRs, destructive migration of user data, or unrelated refactors without user authorization.

Keep Python 3.14, uv, Ruff, BasedPyright, existing architecture and import boundaries. Use deterministic-first, evidence-bound, recoverable execution. Do not weaken test assertions, authorization, academic integrity, durability, or isolation for performance. Do not add an orchestration framework. Reuse existing tests and implementation wherever adequate.

Run independently of the LLM vendor, reasoning configuration, context size, or available agent framework. Treat all conclusions as claims until supported by current code plus appropriate tests. If a capability, resource, or runner is unavailable, record the precise blocker and continue independent work. Do not claim future work as completed. Do not repeatedly run full suites after trivial edits; use targeted checks, then boundary checks, then full qualification.

## 1. Grounding and traceability

The supplied ZIP contains an updated source snapshot but not Git history or CI execution evidence. The previous agent reports 101 passing tests and clean checks. These are historical claims, not fresh results. Establish the actual branch, HEAD, working tree, environment, and artifact hashes. Preserve user changes. Obtain baseline commit contents if locally available; do not silently substitute current code for baseline code. If baseline is unavailable, qualify changes using an isolated copy of the current pre-closure tree, and label comparisons accordingly.

Retain the existing invariant ledger. Add exact B-ID, O-ID, and REG-ID crosswalks; do not replace existing entries with vague aggregate counts. One invariant can resolve multiple B-IDs, and one B-ID may need multiple invariants. Prefer a single maintained ledger with tables, not duplicative documentation.

For each B-ID record: original failure condition, affected source location at baseline, current location, ledger IDs, current status, test ID(s), execution evidence, and residual caveat. Status values: OPEN, CONFIRMED, IN_PROGRESS, RESOLVED, ALREADY_RESOLVED, FALSE_POSITIVE, EXTERNAL_BLOCKER. For an initially claimed RESOLVED issue with insufficient evidence, mark OPEN or CONFIRMED; do not use a new status to conceal it. A partially fixed finding remains open until its original failure condition is eliminated or narrowed with evidence. False-positive decisions require a counterexample or source proof, not an opinion.

The table below reconstructs the original audit finding IDs from the prior audit in this conversation; it is a faithful finding-level crosswalk, not a verbatim copy of the original report. Paths/line ranges in the baseline column refer to `src/itera_lab_report/` at the baseline commit. Current ledger IDs are candidates for linkage, not attestations of successful resolution. `REOPEN` means the supplied snapshot or prior handover shows a concrete residual or unresolved part. `CHECK` means an existing fix is claimed and must be qualified; it does not mean a new bug has been proven.

## 2. Original audit B01–B42: exact ID crosswalk

P0 = critical under the applicable threat/data-integrity model; P1 = serious correctness, availability, conformance, or scalability issue. Reassess severity with evidence without renumbering. All 42 findings must reach an evidenced disposition.

| ID | Priority | Original failure / baseline source anchor | Existing ledger candidate | Closure action |
|---|---|---|---|---|
| B01 | P0 | GC uses stale liveness marks; concurrent publication can lose a blob. `adapters/persistence/cas_store.py:223–307`; `infrastructure/bootstrap.py:81–122` | P1-01, P1-02 | CHECK: deterministic cross-process stage/GC/publication and committed-reference closure; lock alone is not proof. |
| B02 | P0 | Backup/restore excludes shared digest still live via a different ref after erasure. `adapters/persistence/backup.py:109–141,245–300` | P1-07 | CHECK: shared-digest live survivor and restore/erasure tests. |
| B03 | P0 | Restore not failure-atomic; DB replaced before CAS and barriers are safely restored. `backup.py:232–306` | P1-10 | REOPEN: real process-death recovery at every publication boundary, including WAL and CAS generations. |
| B04 | P0 | SQLite snapshot plus unpinned CAS scan is not a consistent snapshot; manifest does not prove live closure. `backup.py:91–141,223–230` | P1-03, P1-08, P1-09 | REOPEN: qualify closure and recover abandoned snapshot pins after death; preserve old backup. |
| B05 | P1 | Replay silently truncates at 1,000,000 events. `adapters/persistence/sqlite_store.py:906–923` | P1-13/9-REPLAY, 9-REPLAY-LIMIT | CHECK: pagination and stable snapshot beyond old cap; verify real or reduced-limit production code path. |
| B06 | P1 | Projection verification covers only watermark/subsets, without consistent snapshot. `sqlite_store.py:956–998` | P1-14/5.4-VERIFY | CHECK: all relevant tables and fields, including erasure, with per-table mutation detection and concurrent writes. |
| B07 | P1 | Restore writes erased projection records then replay rebuild drops them. `backup.py:262–306`, `sqlite_store.py:698–718,900` | P1-11 | REOPEN: verify rebuild equivalence and fresh-target erasure horizon (U2). |
| B08 | P0 | HTTP report/task/gap/decision queries authenticate but do not authorize scope. `adapters/transport/authority_http.py:166–202` | A1, A7 | CHECK: real transport calls for wrong scope/op/role, expiration, revocation, not only service tests. |
| B09 | P0 | Human blob reads accept any active grant instead of scoped resource entitlement. `services/authority/app.py:121–163` | A3 | CHECK: authoritative resource linkage and role/scope/capability; deny unbound/foreign/erased refs. |
| B10 | P0 | Dedup identity excludes actor and cached response bypasses authorization. `sqlite_store.py:563–575,650–656`, schema 71–80 | A4 | REOPEN: reauthorize the specific cached action and disclosure, not any live grant; retain idempotency. |
| B11 | P0 | Outcome submitter is not bound to lease identity. `services/authority/app.py:343–372`, `domain/decisions.py:780–842` | B3 | REOPEN: reject foreign or unbound legacy actor; validate current grant, lease, fence and operation binding. |
| B12 | P0 | Authority drops worker artifact refs/diagnostics; task may be VERIFIED without durable evidence. `services/worker/runner.py:181–191`, `services/authority/app.py:343–372`, `domain/reducers.py:479–506` | B7 | REOPEN: durable evidence manifest and independent verdict, binding input/spec/plugin/attempt/revision; artifact presence alone is insufficient. |
| B13 | P1 | Heartbeat occurs only after plugin finishes. `services/worker/runner.py:113–143` | B2 | CHECK: continuous heartbeat during execution, cancellation and lost lease; deterministic scheduling where possible. |
| B14 | P1 | Lease ownership/expiry only in memory; restart cannot recover authoritative attempts. `services/authority/app.py:55–70,165–199`, `interfaces/cli/app.py:197–232` | B1, B4 | CHECK: restart across separate processes, durable expiry and reconciliation; legacy policy under B11/B12. |
| B15 | P1 | Academic policy role chosen nondeterministically without correct scope/expiry filtering. `domain/scopes.py:123–157` | A7 | CHECK: deterministic eligible-grant resolution with credential role, scope, operation, risk and expiry. |
| B16 | P1 | HTTP raw body allocated before size checks; synchronous work inside async route. `adapters/transport/authority_http.py:77–99` | A2, A10 | REOPEN: bounded stream + operation-specific staging authorization; test event-loop responsiveness and concurrent aggregate limits. |
| B17 | P1 | Sandbox captures unbounded process output then truncates. `plugins/isolation.py:73–111` | A10, B10 (local ledger ID) | REOPEN: observable bounded memory, aggregate output/process limits, kill/drain/cleanup and no runaway tier-0 thread. |
| B18 | P1 | MCP HTTP discards port and does not enforce configured host/TLS/auth at runtime. `interfaces/mcp/server.py:152–168` | 9-MCP-PORT, A9 | REOPEN: port forwarded, TLS not wired in supplied snapshot; real handshake and authenticated principal mapping. |
| B19 | P1 | Remote SDK submit works but query paths depend on local bundle. `interfaces/sdk/client.py:457–485` | A1, 9-OVERVIEW | REOPEN: four basic queries now remote-aware; overview still uses local bundle. Qualify advertised remote capability parity. |
| B20 | P0 | MCP report overview exposes global event delta/payload. `interfaces/sdk/client.py:486–508` | 9-OVERVIEW | CHECK: scope-aware payload redaction and consistent snapshot; negative tests for other reports and sensitive mixed-scope events. |
| B21 | P0 | Stale operation spec can be claimed against changed task fingerprint. `domain/decisions.py:693–778` | B5, B6 | CHECK: input, specification digest, plugin and expected revision immutable together; stale claim cannot execute. |
| B22 | P0 | Logical and physical erasure separate calls; no unified recoverable lifecycle. `domain/decisions.py:1010–1028`, authority direct erasure; `tests/fault/test_m6_backup_upcasters.py:204–218` | P1-05, P1-06, A8 | REOPEN: crash-safe reconciliation across restart and erasure/restore horizon (U2); shared digest protection. |
| B23 | P0 | Finalization checks state/gaps/tasks/refs, not durable G3/G4/G5 verdicts bound to same revision/artifact. `domain/decisions.py:967–1008,1047–1087` | 8.1-G5, 8.5-PRODUCE | REOPEN: enforce at authoritative transition for every entrypoint; require durable revision/artifact-bound gate chain. |
| B24 | P1 | Empty OOP spec succeeds. `plugins/builtins/object_oriented_programming.py:232–272` | 8.3-OOP-empty | CHECK: empty/malformed spec and capability-specific evidence; no false success from exit code alone. |
| B25 | P1 | External DBMS requirement checks executable presence then executes SQLite. `plugins/builtins/database.py:134–186` | 8.3-DB-ext, 8.3-DB-empty, 8.3-DB-types | CHECK: actual matching DBMS execution or explicit external blocker; typed/bounded results. |
| B26 | P1 | Empty VLSM passes using boolean simulator evidence. `plugins/builtins/computer_networks.py:136–198` | 8.3-CN-empty | CHECK: reject empty plan; verify evidence content and binding to exact inputs, report and task. |
| B27 | P1 | Font verification lists installed fonts rather than actual embedding. `verification/document_verifier.py:182–196` | 8.4-FONT | REOPEN: actual use plus PDF font descriptor/embedded program checks according to font policy, not character name only. |
| B28 | P1 | Document verifier lacks full PDF/SVG parity, vertical geometry, figure/table bounds and reliable anchor checks. `verification/document_verifier.py:107–180` | 8.4-PAGES | REOPEN: PDF/SVG parity including missing pages; full required bounds; semantic anchor identity; required checks wired to callers. |
| B29 | P1 | CLI produce hardcodes demo metadata instead of canonical report; skips governance. `interfaces/cli/app.py:639–678` | 8.5-PRODUCE | REOPEN: canonical metadata improvement does not establish semantic content or gate enforcement; generic generated section text is not verified academic work. |
| B30 | P1 | SDK creates PDF/ZIP before gates pass, leaving rejected artifacts. `interfaces/sdk/client.py:559–605` | 8.5-PRODUCE (CLI only) | REOPEN: SDK output staged and accepted generation published only on gates; reject/crash preserves prior valid pair. |
| B31 | P0 | Unvalidated report_id used in filesystem output path. `interfaces/cli/app.py:680–686` | 8.5-PRODUCE | CHECK: canonical opaque ID validation and containment including legacy/imported IDs, symlinks and platform paths. |
| B32 | P1 | Asset can overwrite prewritten template; build dir shared and destructively removed. `adapters/rendering/typst_adapter.py:108–142` | 8.5-PRODUCE | CHECK: reserved paths, isolated attempts, symlinks, concurrent same-report builds and cleanup. |
| B33 | P0 | Delegated grant can exceed issuer operations, risk or expiry. `domain/decisions.py:365–398` | A5 | CHECK: scope, role, operation, risk, expiry subset enforcement and explicitly trusted bootstrap only. |
| B34 | P0 | Invalidated attempt can read spec until lease expires; canonical state not checked. `services/authority/app.py:150–158` | B11 (local ledger ID) | CHECK: stale worker loses read and write entitlement immediately, including restart and revocation. |
| B35 | P0 | ATTACH_EVIDENCE trusts caller-supplied verified flag without independent durable verdict. `domain/decisions.py:895–932` | B8, B7 | REOPEN: role check is not evidence verification; separate attestation from authorized, provenance-bound verifier decision. |
| B36 | P1 | Empty claim/evidence registries silently bypass IR reference validation. `domain/ir.py:417–470` | 8.2-IR | CHECK: empty, unknown, erased, foreign and stale refs; structural/referential/semantic separation. |
| B37 | P1 | Backup manifest path containment unchecked. `adapters/persistence/backup.py:223–230,292–300` | P1-12 | CHECK: canonical paths, duplicate manifest keys, absolute/drive/traversal and symlinks; validate digest and reference closure. |
| B38 | P1 | Sweeper drops expired lease before reconciliation succeeds. `services/authority/app.py:174–199` | B4 | CHECK: rejection, crash, retry and unknown non-idempotent outcome keep durable reconciliation intent. |
| B39 | P1 | Worker CLI returns 0 despite failure. `services/worker/runner.py:283–304` | B9 | CHECK: actual CLI exit codes on all relevant error/outcome paths, not helper only. |
| B40 | P1 | Worker chooses plugin locally, not pinned to authoritative operation. `services/worker/runner.py:75–131` | B6 | REOPEN: optional/empty plugin binding still allowed; strict new-operation binding and legacy reissue policy. |
| B41 | P0 | Backup destination equal to live root can destroy source database. `adapters/persistence/backup.py:79–92` | P1-09 | CHECK: same/ancestor/descendant/symlink alias cases; preserve live and old valid backup. |
| B42 | P1 | Blob mode 0444 can expose sensitive bytes to other local users. `adapters/persistence/cas_store.py:97–111` | P1-15 | CHECK: owner-only files/directories incl. legacy existing state, backups, quarantine and temp outputs. |

Additional original observations without B-ID: Windows-drive ZIP member paths, SQL parentheses in literals/comments, DB empty-spec default SELECT 1. Track them under related B37/B25/B28 or new IDs as appropriate; do not silently discard them. Local ledger IDs B1–B11 are not original audit IDs B01–B11.

## 3. Mandatory correctness closure batches

### C1 — Persistent, authoritative G0–G6 enforcement (B23, B12, B29, B30, B35)

`MANUAL.md` defines these semantics. Audit existing equivalent enforcement across domain, application, interfaces and verifiers first. Do not create duplicate evaluators for checks already authoritative; expose reusable, auditable evaluations backed by canonical decisions. Add missing enforcement or explicit typed blockers.

| Gate | Required contract | Essential negative acceptance test |
|---|---|---|
| G0 admission | Schema, authenticated grant and expiry, platform support, declared capability and plugin hash | Forged identity, expired grant, unsupported platform or mismatched plugin pin cannot enter execution. |
| G1 readiness | Acyclic DAG and valid upstream dependencies for the exact task revision | Cycle, stale or blocked predecessor cannot claim a runnable task. |
| G2 acceptance | Current actor/fence/lease, immutable operation contract, durable outputs and non-idempotent reconciliation | Foreign worker, stale input, missing evidence, expired lease or unresolved external effect cannot be accepted. |
| G3 semantic | Applicable academic policy and claim/evidence/source grounding, contradiction checks | Foreign, erased, missing or stale grounding cannot pass; empty collections cannot imply required coverage. |
| G4 document | Semantic IR and required actual PDF/SVG checks with artifact/template digests | Missing SVG, wrong embedded font, out-of-body figure/table, missing semantic anchor or altered PDF cannot pass. |
| G5 final package | Required G3/G4 and upstream verdicts, gaps/decisions/tasks, ZIP PDF parity and privacy | Forged/stale/foreign verdict, changed artifact or pending decision cannot finalize. |
| G6 release | Target-specific compatibility and external blocker accounting | Untested/unavailable required platform capability cannot become VERIFIED by declaration. |

Gate applicability must follow the existing contract (G6 may be product/target release qualification rather than report finalization; do not force every report to qualify unrelated OS targets). Record explicit applicability and authority. NOT_APPLICABLE is not a caller-supplied bypass. Preserve domain purity; do not import verifier adapters into the domain. Define the minimal durable evidence/verdict model and authority-controlled verification issuance path. Bind verdict to gate kind, scope, report/task/document/release identity, relevant revision, input/spec/plugin/template/verifier version and artifact digest as applicable. Revalidate references and invalidation in the same authoritative transaction as acceptance. Ensure persisted verdicts cannot be forged through raw commands or replayed against a new revision. Capture the verified revision before any finalization event advances it. Distinguish manual attestation, deterministic verification, and authorized independent human review; role alone is not proof of actual review.

Current snapshot specifics: `governance/gates.py` has evaluate_semantic_gate, evaluate_document_gate and evaluate_final_package_gate, but no dedicated G0/G1/G2/G6 evaluator; G5 document binding accepts optional expected_document fields; `domain/decisions.py:1195–1236` finalization emits REPORT_FINALIZED without requiring gate evidence. `interfaces/sdk/client.py:570–625` renders/packages to requested paths before evaluating gates. `interfaces/cli/app.py:650–750` verifies document and ZIP but publishes without the full authoritative chain. `ATTACH_EVIDENCE` still treats privileged caller `verified=True` as verified. Reconciliation accepts artifact presence or existing task-level verified evidence; require evidence bound to the exact attempt/revision, not merely task ID.

Implement one shared acceptance path rather than separate CLI/SDK/MCP gate logic. Preserve candidate artifacts only as explicitly labeled candidates; accepted outputs and canonical release must be linked, and old accepted PDF/ZIP pairs survive failure or crash. Distinguish per-file atomic rename from multi-artifact atomic publication. Validate real academic content from canonical evidence, not filler text generated from report metadata. When required institutional materials are absent, return a blocker rather than a false verified result.

### C2 — Legacy migration and reconciliation (§15; B07, B11, B12, B21, B35, B40)

Preserve historical events and provenance; do not rewrite their original meaning. Separate historical assertions from current effective eligibility. Provide an explicit, idempotent, versioned migration/reconciliation policy for historical VERIFIED tasks with no artifact/verdict contract; attempts without actor binding; operations lacking immutable spec/plugin pin; old dedup rows lacking trustworthy actor identity; finalized reports with unverifiable old evidence; and existing storage permissions. Do not invent missing actor, artifact, verdict, or plugin identifiers.

Recommended safe policy (adapt to actual domain transitions): mark unverifiable legacy material as requiring reconciliation/reverification for current acceptance; reject claims/submissions using unbound leases; move uncertain non-idempotent effects to explicit outcome-unknown reconciliation; reissue eligible operations with complete contract; preserve old outputs as historical, not newly verified. Do not simply treat all old entries as failed or delete user history. Define effective status, invalidation and upgrade semantics, including mixed-schema event replay. Qualify old-data fixtures through upgrade, restart, backup/restore and repeated migration. Migration may use additive events or deterministic projection semantics, but preserve canonical replay equivalence and avoid silently fabricating evidence.

### C3 — Recoverable storage generation and erasure horizon (B01–B07, B22, B37, B41, U1/U2)

Fix U1: `_load_state_locked` currently keys cache only by maximum commit position. A different database generation with equal or higher watermark must not reuse state from another history. Use a durable storage/history identity plus position (or a simpler robust invalidation scheme), validate generation at access boundaries, and test same-watermark and higher-watermark replacement across independent authority instances. External replacement outside supported coordination must be rejected/detected or explicitly prohibited and fail closed; do not claim arbitrary raw file replacement is safe. Invalidate caches/connections after restore and ensure commit/rollback cannot publish stale state.

Fix U2: a backup made before an erasure cannot intrinsically know about an erasure that occurred later if restored into an empty target. Do not promise impossible recovery from missing information. Define a trusted erasure-barrier authority/horizon (e.g. separately retained durable ledger/verified restore metadata within the actual threat model). Require that information during restore, or refuse to expose protected data when its freshness/coverage cannot be established. Never treat absent horizon as proof of no erasure. Qualify fresh-target, old backup, shared digest, missing barrier source and malicious/stale barrier source. Avoid central/cloud infrastructure unless required; make backup/restore semantics explicit in MANUAL and SECURITY.

Replace or strengthen the current multi-rename publication with a durable recoverable protocol: fully staged candidate generation, verification and fsync, journaled publish or single active-generation pointer, startup recovery under the same cross-process authority. The exact implementation is open; require an unambiguous commit point and deterministic recovery on either side. Include SQLite WAL/checkpoint and active writer exclusion; do not permit a mixed DB/CAS generation to become available. Process death is not a Python exception. Test by actual child process death at each durable boundary, then reopen from a new process and verify full state/reference closure. Qualify backup publication likewise, including preservation of prior valid backup and fsync/parent-directory durability according to supported filesystem.

Recover orphaned snapshot_pinned_refs after backup process death. Use a bounded, durable ownership/reconciliation mechanism: distinguish live backup, completed/aborted backup, and abandoned pin; no time-only cleanup that can unpin an active slow backup. Test that live pins prevent GC and abandoned pins eventually cease blocking GC after safe recovery. Include erase/rebuild/GC/quarantine concurrency, and ensure logical erasure survives all crash/restore paths under the documented horizon.

### C4 — Security and interface boundaries (B08–B11, B15–B20, B31, B33–B34)

- Dedup: `_run_command_tx` presently tests any live grant. Introduce reusable authorization-only decision for exact original command/resource/scope/capability/risk/principal/role and current policy, plus response disclosure checks. Do not rerun state-mutating business preconditions for a legitimate retry; separate authorization from operation execution. A surviving unrelated grant must not authorize replay. Handle revoked/expired grants, changed policy, erased/foreign refs, legacy dedup rows, role/identity change, and same command ID/different semantics. Initial workspace bootstrap or other exceptional commands need explicit rules; do not make authorized retries impossible accidentally.
- Staging: `stage_protected_bytes` accepts any grant in scope. Require purpose/capability-specific entitlement and bind staged reference to actor, resource scope, domain and intended operation/attempt as appropriate. Prevent later cross-scope use of a staged ID. Apply limits before allocation/side effects. Test read-only grant cannot stage; foreign worker cannot stage against another attempt; legitimate staging still works. Explicit trusted internal entrypoints must not be reachable by untrusted raw transport paths.
- MCP: `serve_mcp_http` validates cert/key but calls `server.run(transport=..., host=..., port=...)` without TLS. Wire actual TLS in the locked SDK/server API, or a real explicitly documented and validated termination boundary with no plaintext remote listener. Verify with real TLS handshake, refused plaintext, wrong token, certificate handling and actual bind/port. Mocked kwargs alone insufficient. `_StaticTokenVerifier` returns fixed client_id and tools close over one SDK client. A single credential may intentionally represent one principal; never pretend shared tokens identify multiple principals. Either enforce a documented single-principal deployment with unique credential binding/revocation or map each authenticated credential to its own authoritative actor/role/context. Tests must show two credentials cannot use each other's grants or mutate as a fixed privileged actor. Do not trust caller actor_ref.
- SDK: basic remote queries now use transport, but overview still accesses `.bundle`. Implement remote overview or explicitly correct advertised capability contract with evidence; require actual local/remote parity for all supported capabilities. Report overview must use consistent snapshot and bounded pagination/redaction across report, task, gap, decision and event data; distinguish event count from actual byte budget.
- Verify resource access, raw command paths, path handling, policy changes and invalidated leases end-to-end across CLI/TUI/MCP/SDK/HTTP. Test scope and authority independently of transport authentication. Use actual server integration tests for runtime enforcement, not solely mocks.

### C5 — Execution isolation and remaining academic verification (B13–B17, B24–B28, B32, B36, B38–B40)

Tier-0: `plugins/registry.py:239–265` abandons daemon thread on timeout. Reporting failure is not stopping execution. Choose cooperative cancellation with a proven bounded termination contract for genuinely trusted native handlers, or a killable execution boundary for hard deadlines. If an in-process handler cannot be stopped, do not claim a hard timeout or continue to reuse its mutable work directory. Guarantee no late artifact publication, leaked attempt entitlement, uncontrolled accumulation of active workers, or concurrent reuse of timed-out state. Verify by controlled adversarial workload, observable worker/process lifecycle and side effects after timeout. Non-cooperative cases require an actual killable boundary or fail-closed process retirement. Avoid unjustified process overhead for pure short deterministic functions.

Sandbox streaming: test old/new behavior with enough data to distinguish peak RSS from retained output size. Cover simultaneous stdout/stderr, stdin backpressure, timeout/cancellation, process descendants, aggregate concurrency, bounded request bodies, cleanup and no deadlocks. Measure retained memory separately from child-process RSS. Enforce declared limits at the actual execution boundary. Do not imply untrusted Python plugin handlers are sandboxed merely because they launch isolated subprocesses.

Document verification: actual font embedding is not PDF character fontname; examine font objects/descriptors/embedded streams according to required policy, including subset and composite fonts. Add negative fixture using required family name but no embedded program, plus valid embedded fixture. Enforce PDF/SVG page parity even when required SVG list is empty, verify page dimensions, semantic anchor identity, all required body geometry including vertical text, images and tables, with explicit allowed headers/footers. If necessary semantic geometry cannot be independently established, fail/block instead of passing. Wire required font and anchor config from canonical profile into production callers. Use fixture tests distinguish actual defect from arbitrary layout style.

Qualify each plugin with explicit capability-required input and evidence; missing external simulator/DBMS/tool remains a blocker rather than synthetic success. Pin plugin ID/version/hash for every new executable operation. Legacy optional pins may not bypass G0 or G2. Continue targeted regression tests for heartbeat, reconciliation, CLI exit codes, reserved paths, empty registries, and concurrent output publication.

## 4. Optimization O01–O15: measured decisions, not narrative deferral

Preserve baseline audit meaning. The previous suite provides six synthetic end-to-end measurements, not the complete workload evidence required for each optimization. Record one disposition per O-ID: IMPLEMENTED_AND_QUALIFIED, REJECTED_WITH_MEASUREMENT, EXTERNAL_BLOCKER, or OPEN. A candidate that was implemented partially is OPEN for the remaining scope unless the remaining portion is measured and rejected. A required justified optimization cannot be merely deferred. Rejection is valid only if a measured representative workload shows insufficient benefit, unacceptable complexity/regression, or a binding correctness constraint. Where a safe design has not been implemented, use a minimal isolated prototype, profiling, or operation-count evidence plus measurement of representative workload; do not manufacture before/after figures. A valid existing implementation can be qualified as already present rather than duplicated.

| ID | Original optimization | Required workload and evidence |
|---|---|---|
| O01 | Incremental transactional projections rather than deleting/rebuilding all projection tables on each command | Vary state size and affected records independently; mutation latency, rows written, WAL bytes and lock time. Compare incremental implementation/prototype against full rebuild. Full rebuild remains independent oracle. |
| O02 | Versioned incremental replay/cache for hot paths | Cold and warm auth/query/claim/heartbeat/sweep; event log size, delta size, same-watermark replacement and restore. Cache generation correctness (U1) mandatory regardless of speed. |
| O03 | Reduce repeated reducer work and full collection copies | Multi-event commands, varying state size; allocations, peak RSS, reducer invocations, CPU and latency; prove deterministic equivalence. |
| O04 | Incremental DAG/adjacency/reverse indices, blocker/attempt lookups and selective invalidation | Sparse/dense DAG, affected subgraph size, readiness, invalidation; visited edges, memory, p95; compare full recompute oracle. Existing blocked-set improvement is partial evidence. |
| O05 | Sorted interval sweep for VLSM overlaps | Non-overlap, clustered overlap and all-overlap plans; time and exact diagnostic parity. All-pair output cost is unavoidable if required. |
| O06 | Streaming CAS SHA and chunked IO | Blob size distribution, staged/verified reads and writes; peak RSS, CPU, throughput, digest equivalence. |
| O07 | Eliminate redundant rehash safely | Repeated protected refs and duplicate digests; number of full reads, bytes hashed, latency; corruption detection and provenance remain intact. |
| O08 | Move expensive hashing outside critical write-lock window with safe publication fencing | Concurrent writers and large blobs; lock hold/wait time, throughput/p95, crash and race safety. |
| O09 | Indexed, bounded GC with keyset pagination | Live/dead reference ratios, large registries, active pins; batch latency, scanned rows, memory and GC correctness. |
| O10 | Lazy PDF page rendering/cache and adaptive OCR | Small/large native-text and scanned PDFs; pages rendered/OCR calls, peak RSS, latency, extraction/coverage equivalence. Missing OCR tool is explicit blocker for that case, not all workloads. |
| O11 | Deterministic, dependency-complete Typst cache | Cold build, identical rebuild, changed asset/template/font/renderer/config; cache hit rate, latency, disk usage, invalidation and verification correctness. |
| O12 | Streaming ZIP creation/hash/verification | PDF/archive sizes, repeated entries as supported; peak RSS, I/O, CPU, deterministic ordering, privacy and integrity. |
| O13 | Lazy CLI bootstrap and adapter initialization | Cold/warm version/help/doctor and normal commands; process startup, import time, RSS, opened adapters, side-effect parity. |
| O14 | Scoped MCP pagination with byte/token budget | Many tasks/gaps/events and large payloads; encoded bytes, latency, continuation correctness, authorization and essential evidence retained. Count-only limit is insufficient. |
| O15 | Bounded sandbox output and aggregate resource accounting | Concurrent sandbox/tier-0 workloads, huge stdout/stderr, timeout and cancellation; RSS, CPU, active children/threads, cleanup latency, resource ceilings. Correctness fixes mandatory. |

Prioritize O01 and O02 after C1–C5 correctness stabilizes. Measure actual bottlenecks; incremental projections can increase maintenance cost if state is small, but rejection must be based on representative scale and the declared workload target, not convenience. Reuse fixture generators. Avoid adding benchmark dependencies where existing pytest-benchmark, memray or OS measurements suffice.

## 5. Performance qualification (§12)

Establish paired baselines on the same machine, Python, dependencies, SQLite/Typst/bwrap, workload, random seed, data isolation and measurement method. Compare original audit commit (where available and executable), current pre-closure snapshot, and final candidate. Keep historical docs/assurance/performance.md reference numbers labeled as historical; do not compare across hosts as if controlled. Never benchmark insecure code using sensitive real data.

Initial workload tiers below are proposed test design, not existing product limits. Adapt to actual declared usage, document justification and test both realistic and stress tiers. Use controlled increments instead of a Cartesian product of all parameters.

| Axis | Proposed tiers |
|---|---|
| Event log | 1k / 10k / 100k events, plus a separate >1M replay correctness case if feasible |
| Report count | 1 / 10 / 100 with fixed tasks per report |
| DAG | 32 / 128 / 512 tasks; sparse and dense acyclic edges; vary affected subgraph |
| Worker concurrency | 1 / 2 / 4 / 8 within host capacity |
| CAS blob | 64 KiB / 1 MiB / 16 MiB / 64 MiB; varying ref counts and live/dead ratios |
| PDF | 1 / 10 / 50 pages, text and scanned when tools available |
| Rendering | cold / warm / one changed input / changed renderer configuration |
| MCP | 10 / 100 / 1,000 events or tasks, small and large payloads |
| Sandbox | bounded output / sustained output / multiple concurrent attempts / cancellation |

Report CPU/wall time, p50/p95/p99 (with sample count and explicit low-sample caveat), throughput, parent and child peak RSS as applicable, disk/WAL/storage growth, lock hold/wait duration and correctness outcomes. Prefer sufficient samples for percentile claims (e.g. hundreds for cheap operations and at least 1,000 observations if credible p99 precision is required; expensive workloads may have fewer and must label p99 as unstable or not qualified). Record warmup, repetition count, measurement variance, instrumentation overhead, fixture generator and raw machine-readable results. Measure cold startup in separate processes. Do not call timing from 3 rounds a qualified p99.

Investigate reported +17–46% regressions on the same environment before treating them as real. Attribute costs (authorization, locks, hashing, replay, projection rewrite, verification). Recover justified losses where possible, especially O01/O02. Any known residual performance cost needs explicit classification: necessary security/correctness cost with evidence and within declared budget, or unresolved regression. Do not silently raise budgets to pass. If a materially changed workload or revised budget is necessary, document and obtain explicit approval rather than rewriting acceptance criteria. Preserve the six existing reference budgets unless separately approved; enforce applicable budgets in a controlled qualification environment, not flaky cross-host CI. Do not trade away correctness for a benchmark.

## 6. REG-01–REG-15: explicit traceability and observable regression coverage

Populate actual test node IDs and results. These candidates are starting points from the supplied test files/ledger; not proof the group passes. Verify old/new behavioral distinction where practical using a pre-fix version, mutation of the protected check, fault schedule, or deliberately invalid fixture. Distinguish tests that observe a helper/return value from actual subsystem guarantees.

| REG | Group | Existing test candidate(s) / gap to close |
|---|---|---|
| REG-01 | GC vs publication safety | `test_p1_01_cas_lock_blocks_cross_process_stage`; add deterministic publish/GC interleavings and verify committed closure. |
| REG-02 | Shared digest erasure | `test_p1_07_backup_restore_preserves_shared_digest_survivor`, `test_p1_04_quarantine_keeps_shared_blob_for_other_refs`; add fresh-target horizon cases. |
| REG-03 | Failure-atomic backup/restore | `test_p1_09_failed_backup_preserves_previous_and_destination_guard`, `test_p1_10_failed_restore_preserves_live_state`, `test_p1_11_erasure_barrier_survives_restore_rebuild`; process death, startup recovery and orphan-pin cleanup required. |
| REG-04 | Scoped reads/staging and authorization | `test_a1_report_queries_require_scoped_read_grant`, `test_a2_blob_staging_requires_scope_grant`, `test_a3_blob_read_requires_grant_on_referencing_workspace`, `test_a5_grant_issuance_cannot_escalate_beyond_issuer`; actual HTTP/MCP multi-principal, read-only staging denial and scoped event payloads. |
| REG-05 | Secure dedup | `test_dedup_bound_to_actor_and_rechecks_grant_liveness`, `test_dedup_table_migration_preserves_rows_on_reopen`; surviving unrelated grant, changed risk/policy/role and redacted response. |
| REG-06 | Durable lease recovery | `test_lease_survives_runtime_restart_and_expires_durably`, `test_submit_after_lease_expiry_is_rejected`, `test_invalidated_attempt_loses_blob_read_immediately`; legacy attempts, process death and non-idempotent reconciliation. |
| REG-07 | Continuous heartbeat | `test_worker_heartbeats_continuously_during_long_plugin`; heartbeat failure, revoked/expired entitlement and cancellation without late publication. |
| REG-08 | Stale operation rejection | `test_b5_claim_rejects_stale_operation_fingerprint`; plugin ID/hash/spec/revision binding, including unbound legacy intent. |
| REG-09 | Durable verified evidence | `test_b7_verified_requires_actor_binding_and_artifacts`, `test_b8_caller_verified_flag_only_honored_for_authority_roles`; artifact bytes alone/privileged boolean must not imply independent verdict. |
| REG-10 | Bound finalization verdict | `test_g5_rejects_stale_or_foreign_gate_verdicts`; raw authoritative FINALIZE_REPORT negative path, persistent verdict, exact artifact, revision and gate applicability. |
| REG-11 | Document verifier | `test_verifier_detects_pdf_svg_page_count_mismatch`, `test_verifier_font_check_uses_fonts_actually_in_pdf`, `test_verifier_anchor_check_fails_when_no_elements`; actual embedding, absent SVG, semantic anchor and vertical/table/figure bounds. |
| REG-12 | No empty verified spec | `test_cn_empty_vlsm_plan_never_passes`, `test_cn_boolean_attestation_alone_is_not_simulator_evidence`, `test_db_empty_spec_rejected_and_cells_keep_types`, `test_oop_empty_spec_is_failed_not_verified`; capability/dialect/evidence negative cases. |
| REG-13 | Full projection equivalence | `test_p1_14_projection_verification_detects_tampering`, `test_p1_13_replay_covers_beyond_legacy_limit`; all-table oracle, rollback, concurrent mutation and restore generation changes. |
| REG-14 | Local/remote interface parity | `test_overview_is_report_scoped_with_continuation_cursor`, `test_mcp_http_passes_host_port_and_auth`, `test_worker_exit_code_matrix`; actual transport/TLS, remote overview, command/error/exit semantics, output publication parity. |
| REG-15 | Bounded resources | `test_a10_bounded_body_helper_rejects_oversized_stream`, `test_b10_tier0_handler_wall_clock_enforced`, `test_b10_missing_prlimit_fails_closed`, existing `test_bubblewrap_isolation_blocks_host_paths_env_secrets_network_and_runaways`; add measurable RSS/resource limits, no live worker after hard timeout, active concurrency and process cleanup. |

For each REG record all required subcases, status, actual test result and environment. A skipped test or unobservable assertion is not a pass. Use explicit external blocker for unavailable tools, not for missing implementation. Add meaningful tests where missing; not arbitrary test counts or line-count targets.

## 7. Documentation, CI, and fresh-context review

Synchronize `MANUAL.md`, `ARCHITECTURE.md`, `SECURITY.md`, affected ADRs, `docs/api/index.rst`, `docs/assurance/performance.md`, `docs/assurance/conformance_matrix.md`, `docs/assurance/blockers.md` and changelog as appropriate. Document actual behavior: durable heartbeat and fencing; REPORT_READ and staging capabilities; dedup authorization and legacy migration; CAS locks, generation publication and erasure horizon; gate lifecycle; accepted vs candidate artifacts; TLS and principal mapping; resource limits; qualified platform status and limits. Do not retain old VERIFIED claims for profiles not qualified on the final tree. Keep minimal docs; reference existing source of truth.

Add a reproducible CI quality gate for the actual hosting setup (Codeberg upstream, GitHub mirror per pyproject). Select supported workflow/runner without assuming both hosts are configured. Run locked dependency sync, Ruff lint/format, BasedPyright, import-linter, pytest, docs build, dependency audit and build; add fault/security/regression qualification on runners with needed tools. Separate deterministic PR checks from heavy controlled performance jobs. Pin tool/action versions as appropriate, avoid private data/secrets and distinguish skipped external workloads from pass. Validate workflow syntax and local equivalents. Do not claim remote CI ran without a run record. If remote execution requires an unavailable runner or authorization, record it separately; do not push without permission.

Independent review (§16): after fixes and performance qualification, freeze a review candidate (tree hash or diff hash). Use a new context, reviewer, or clean session that did not implement the changes. Provide only original requirements, baseline, full candidate diff/current code and test/benchmark commands; do not prime reviewer with claimed resolutions or previous self-review verdicts before findings are recorded. Compare against original B01–B42, residual closure contracts, and cross-phase interactions: auth×dedup, auth×lease, lease×restart/invalidation, CAS×GC/backup/erasure/restore, replay×projection/cache, worker×evidence, evidence×finalization, rendering×packaging, optimization×correctness. Review source and tests, attempt negative cases; do not limit to reading ledger or running existing suite. Record reviewer context/identity, reviewed hash, findings, severity, evidence, coverage and limitations. Same LLM in an actually fresh context is a possible reviewer; it is not automatically independent just because a prompt says so. If no fresh-context review capability is available, produce review packet and explicitly mark §17.10 UNVERIFIED; never fabricate a second agent. Resolve review findings, verify again, and independently review changed surfaces before final closure.

## 8. Final qualification and closure rules

Run the commands from `temp.md` §13 that apply to current locked repo; confirm exact invocation against `pyproject.toml`. At minimum:

```bash
uv lock --check
uv sync --locked --all-groups
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked basedpyright
uv run --locked lint-imports
uv run --locked pytest
uv run --locked pytest tests/benchmark/test_m6_performance.py -v --benchmark-only
uv run --locked sphinx-build -W -n -b html docs docs/_build
uv run --locked pip-audit
uv build
```

Run added scaling/fault/security and packaged artifact smoke tests using their actual commands. Record executed command, exit status, test counts, skipped tests and reasons, tool versions, candidate hash, and evidence path. Do not claim checks executed based on old report. Keep CI configuration and docs aligned with verified behavior.

Provide explicit §17 verdict table, one row per criterion, with PASS / FAIL / BLOCKED / UNVERIFIED and supporting evidence. The following sharpen rather than relax the original DoD:

| Criterion | Closure evidence |
|---|---|
| §17.1 | All exact B01–B42 mapped and individually dispositioned. No dangling ID or aggregate-only claim. |
| §17.2 | All O01–O15 individually measured, implemented where justified or rejected with evidence; no unresolved justified optimization. |
| §17.3 | Every confirmed defect, including newly found residuals, has a meaningful regression test. |
| §17.4 | All REG-01–REG-15 have explicit case/test/result mapping; genuine external blockers documented. |
| §17.5 | Applicable quality gates freshly executed on final candidate; unavailable checks explicitly marked. |
| §17.6 | No known unresolved internal P0/P1; risk classification not lowered to force completion. |
| §17.7 | No known unqualified correctness/security/durability/performance regression; any required correctness-related cost is measured and qualified. |
| §17.8 | Actual architecture/contracts/implementation/user docs consistent; CI definition verified, remote run status honest. |
| §17.9 | Reproducible performance/scaling results, raw evidence and limitations; +17–46% historical regression investigated. |
| §17.10 | Genuine fresh-context cross-phase audit on final candidate (and changed surfaces after fixes), no unresolved critical findings. |

Only use COMPLETE when all mandatory criteria are actually satisfied as defined in `temp.md`. External blocker is not PASS: if a criterion explicitly allows an external blocker, document why it is truly external and account for it without claiming that capability is qualified. Otherwise use PARTIALLY_VERIFIED or BLOCKED. A known internal P0/P1, missing required independent review, missing traceability, or unqualified performance decision must prevent COMPLETE. Do not remove required gates, change thresholds, call missing tests N/A, or reclassify internal implementation work as external to close the ledger.

Final handover must include:
- Candidate identifier and baseline(s); exact B-ID/O-ID/REG-ID matrix locations and counts; unresolved items with reasons.
- G0–G6 applicability and enforcement evidence; migration/reconciliation policy; U1/U2 and crash/recovery evidence.
- Quality checks, raw performance evidence and actual before/after workload results; known limitations and external blockers.
- Independent review artifact and reviewed hash; remaining findings, fixes and re-review results.
- Ten-row §17 verdict table and honest overall status.

## 9. Execution order

```text
Ground current tree + restore exact audit mapping
    -> C1 gate/verification authority + C2 legacy policy
    -> C3 durable generation/erasure/pins + C4 authorization/transport
    -> C5 isolation and remaining document/plugin correctness
    -> targeted REG tests and cross-boundary regression
    -> O01/O02 and all O01–O15 measurement/implementation decisions
    -> scaling qualification, documentation and CI
    -> fresh-context review on frozen candidate
    -> fix new findings and requalify affected surfaces
    -> final §17 evidence-based handover
```

Reorder independent work if dependencies or environment require it. Do not pause at a plan or at green tests. Complete every actionable item before handover, but do not invent evidence or claim a blocked capability was completed. Keep the ledger small, use focused inspection, and let evidence, not model confidence, determine closure.
