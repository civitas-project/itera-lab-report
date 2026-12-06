# Remediation Ledger — temp.md directive (audit baseline 4f1ea9d)

Format: ID | Root cause | Status | Evidence | Regression test
Catatan: directive tidak memuat daftar per-ID B01–B42; pemetaan ID eksak tidak dapat direkonstruksi
dari directive saja. Ledger memakai invariant §5–§9 sebagai identitas temuan.

## Phase 0 baseline (HEAD 4f1ea9daa93c248f9d247c5febe8ad0039a53372, branch main, tree bersih kecuali temp.md)
- pytest: 50 passed (67.27s)
- ruff check: All checks passed; ruff format --check: 114 files already formatted
- lint-imports: Contracts: 4 kept, 0 broken
- basedpyright: 0 errors, 78 warnings

## Phase 4 (§8) — Academic Correctness & Finalization
| ID | Root cause | Status | Evidence | Regression test |
|---|---|---|---|---|
| 8.1-G5 | verdict tidak terikat target/revision | RESOLVED | gates.py G5 binding (G3 report+revision, G4 document) | test_remediation_phase4.py::test_g5_rejects_stale_or_foreign_gate_verdicts |
| 8.2-IR | empty registry disable referential validation | RESOLVED | domain/ir.py fail-closed; adapter+SDK terima registry | test_ir_* (2 tests) |
| 8.3-CN-empty | empty plan + boolean attestation | RESOLVED | computer_networks.py: empty violation + simulator_evidence content required | test_cn_* (2 tests) |
| 8.3-DB-empty | empty spec false success | RESOLVED | database.py empty rejection + no default query | test_db_empty_spec_rejected_and_cells_keep_types |
| 8.3-DB-paren | naive paren counting | RESOLVED | database.py string/comment-aware scanner | test_db_static_paren_check_ignores_strings_and_comments |
| 8.3-DB-ext | binary presence = execution proof | RESOLVED | database.py always BLK-TOOLS-EXTERNAL when dialect required | test_db_external_binary_presence_is_not_execution_proof |
| 8.3-DB-types | cell types destroyed | RESOLVED | database.py native JSON cell types + row cap/truncated | test_db_empty_spec_rejected_and_cells_keep_types |
| 8.3-OOP-empty | empty spec verified | RESOLVED | object_oriented_programming.py explicit empty rejection | test_oop_empty_spec_is_failed_not_verified; registry handler-error wrap (test_registry_*) |
| 8.4-FONT | installed-font listing instead of embedded fonts | RESOLVED | document_verifier.py checks PDF char fontnames | test_verifier_font_check_uses_fonts_actually_in_pdf |
| 8.4-PAGES | no PDF/SVG page-count compare; silent anchor skip | RESOLVED | document_verifier.py mismatch + unavailable-anchor errors; image bounds | test_verifier_detects_pdf_svg_page_count_mismatch, test_verifier_anchor_check_fails_when_no_elements |
| 8.5-PRODUCE | hardcoded metadata, non-canonical, non-atomic | RESOLVED | cli/app.py _produce_canonical_report: state-derived metadata/sections, isolated staging, publish-after-verify; typst reserved-path guard; zip atomic publish | test_cli_produce_* (2 tests), test_typst_asset_staging_*, test_zip_packager_failure_* |

## Phase 5 (§9) — Interface Conformance
| ID | Root cause | Status | Evidence | Regression test |
|---|---|---|---|---|
| 9-OVERVIEW | get_report_overview memakai list_events global (bukan report-scoped); tidak ada continuation cursor (hanya truncated bool) | RESOLVED | report_id-filtered list_events + next_changes_since_position | test_overview_is_report_scoped_with_continuation_cursor |
| 9-MCP-PORT | serve_mcp_http: `_ = port` | RESOLVED | host/port forwarded | test_mcp_http_passes_host_port_and_auth |
| 9-REPLAY-LIMIT | replay_state limit=1_000_000 diam-diam memotong replay | RESOLVED | paginated snapshot replay | test_p1_13_replay_covers_beyond_legacy_limit |
| 5.4-VERIFY | verifikasi projection parsial | RESOLVED | full-table snapshot verification (lihat P1-14) | test_p1_14_* |

## Phase 1 (§5) — CONFIRMED via discovery + validasi
| ID | Root cause | Status | Evidence | Regression test |
|---|---|---|---|---|
| P1-01 | GC/erase/stage race lintas proses | RESOLVED | cas_storage_lock (flock) stage/GC/erase/read; execute_command holds CAS lock across check+commit | test_p1_01_cas_lock_blocks_cross_process_stage |
| P1-02 | GC hapus staging aktif | RESOLVED | stage holds CAS lock whole publish+pin | test_p1_01_* |
| P1-03 | backup tidak pin | RESOLVED | snapshot_pinned_refs diisi saat backup (CAS lock), dibersihkan setelahnya | test_p1_09_* |
| P1-04 | Quarantine move blob bersama shared-digest | RESOLVED | copy-to-quarantine bila ref live lain berbagi digest | test_p1_04_quarantine_keeps_shared_blob_for_other_refs |
| P1-05 | Erasure CAS vs event non-atomik | RESOLVED | erase_ref_fully unified + reconcile_erasure_barriers saat startup | test_p1_05_unified_erasure_and_crash_reconciliation |
| P1-06 (=A8) | Erasure tidak terikat workspace | RESOLVED | binding domain + unified service | test_a8_* + test_p1_05_* |
| P1-07 | Backup/restore buang shared digest | RESOLVED | closure-only copy; restore suppression dikurangi live shas | test_p1_07_backup_restore_preserves_shared_digest_survivor |
| P1-08 | Backup bukan snapshot konsisten | RESOLVED | CAS lock + pins + closure persis; blob live hilang/rusak menggagalkan backup | test_p1_09_* |
| P1-09 | Create backup hancurkan lama dulu | RESOLVED | staging sibling + swap publish + collision guard | test_p1_09_failed_backup_preserves_previous_and_destination_guard |
| P1-10 | Restore tidak failure-atomic | RESOLVED | staging generation terverifikasi lalu rename-swap di bawah CAS lock + rollback; WAL sidecar ikut generasi lama | test_p1_10_failed_restore_preserves_live_state |
| P1-11 | Erasure barrier hilang dari projection setelah rebuild | RESOLVED | _sync_projections union erasure_barriers; verify membandingkan union (fresh-target pasca-backup = U2 limitation) | test_p1_11_erasure_barrier_survives_restore_rebuild |
| P1-12 | Manifest rel_key tidak divalidasi | RESOLVED | regex canonical + digest/prefix + containment | test_p1_12_restore_rejects_traversal_manifest |
| P1-13/9-REPLAY | replay tertruncasi 1M | RESOLVED | paginated snapshot replay tanpa cap | test_p1_13_* |
| P1-14/5.4-VERIFY | verifikasi projection parsial | RESOLVED | satu read-tx, 13 tabel penuh incl. barriers | test_p1_14_projection_verification_detects_tampering |
| P1-15 | Permission blob 0o444 | RESOLVED | dirs 0o700, staging 0o600, blob 0o400 | test_p1_15_cas_permissions_are_owner_only |
| FP | erase live sudah reference-aware; stage publish+readback sebelum pin; online backup API benar; _sync_projections full | FALSE_POSITIVE (parsial) | cas_store.py:91-116,337-389; backup.py:91-98 | — |

## Phase 2 (§6) — CONFIRMED
| ID | Root cause | Status | Evidence | Regression test |
|---|---|---|---|---|
| A1 | Query tanpa scoped authorization | RESOLVED | REPORT_READ di service; actor threaded HTTP/MCP/SDK; remote query transport | test_a1_report_queries_require_scoped_read_grant |
| A2 | Staging tanpa authz, body penuh dulu | RESOLVED | scope_ref wajib + grant check; streaming bounded body 413 | test_a2_blob_staging_requires_scope_grant + test_a10_* |
| A3 | Blob read any-grant | RESOLVED | REPORT_READ pada report yang mereferensikan ref | test_a3_blob_read_requires_grant_on_referencing_workspace |
| A4 | dedup tidak terikat actor | RESOLVED | sqlite_store schema v2 (actor PK+hash+role), migration, liveness recheck on hit | test_remediation_dedup.py (2 tests) |
| A5 | grant escalation | RESOLVED | decisions ISSUE_GRANT subset checks (ops/risk/expiry/scope/role privilege) | test_a5_grant_issuance_cannot_escalate_beyond_issuer |
| A6 | workspace self-bootstrap | RESOLVED (domain) | decisions: credential role gate (worker/agent blocked); role plumbed envelopes→service (transport wiring in Batch E) | test_a6_worker_credential_cannot_bootstrap_workspace |
| A7 | nondeterministic role resolution | RESOLVED | scopes.authorize_operation: scope/op/expiry-filtered deterministic fail-closed resolution; credential role override plumbed | test_a7_role_resolution_deterministic_and_scope_aware |
| A8 | cross-workspace erasure | RESOLVED (domain) | decisions ERASE derives referencing workspaces from state; unbound/foreign refs rejected | test_a8_erasure_bound_to_referencing_workspace |
| A9 | MCP HTTP host/port/TLS/auth divalidasi tidak diterapkan (`_ = port`) | RESOLVED | host/port forwarded to run(); StaticTokenVerifier bearer auth (--auth-token-env); non-loopback requires TLS+auth | test_mcp_http_passes_host_port_and_auth |
| A10 | Limits setelah full read | RESOLVED | bounded streaming HTTP+sandbox readers; plugin input cap; payload string-byte cap | test_a10_* |

## Phase 3 (§7) — CONFIRMED
| ID | Root cause | Status | Evidence | Regression test |
|---|---|---|---|---|
| B1 | in-memory leases | RESOLVED | claim/heartbeat events carry actor/worker/expiry/spec_sha; runtime derives leases from canonical state; startup sweep; resurrection guard | test_lease_survives_runtime_restart_and_expires_durably |
| B2 | heartbeat timing | RESOLVED | runner heartbeat thread during invoke+delay at TTL/3 | test_worker_heartbeats_continuously_during_long_plugin |
| B3 | submit actor binding | RESOLVED | domain submit+heartbeat require att.actor_ref == credential actor; worker_id label consistency; expiry checked | test_b7_verified_requires_actor_binding_and_artifacts, restart test foreign heartbeat |
| B4 | sweep pop-before-success | RESOLVED | sweep pops only after ACCEPTED; reconcile-unknown path; constructor startup sweep; durable candidates | test_lease_survives_runtime_restart_and_expires_durably |
| B5 | stale spec/fingerprint | RESOLVED | claim requires op.fp == node.fp; spec_sha256 stored at intent, returned in lease, verified by worker on download | test_b5_claim_rejects_stale_operation_fingerprint |
| B6 | plugin not bound | RESOLVED (core) | intent stores plugin_id/hash; lease returns them; runner refuses mismatched plugin + registry hash check. CLI echo-plugin issuance path unchanged (empty binding) | registry/runner checks (code) |
| B7 | string-only VERIFIED | RESOLVED | verified requires bound artifact_refs (tx-validated staged refs, erased rejected) else capped RESULT_CANDIDATE; runtime forwards artifacts+diagnostics; reconcile same gate | test_b7_verified_requires_actor_binding_and_artifacts + fault suite |
| B8 | caller verified flag | RESOLVED | attach stores verified only for HUMAN/SYSTEM/VERIFIER grant roles | test_b8_caller_verified_flag_only_honored_for_authority_roles |
| B9 | worker exit codes | RESOLVED | worker_exit_code mapping from envelope/task_state; DomainError/transport mapped | test_worker_exit_code_matrix |
| B10 | Tier isolation unenforced, prlimit opsional | RESOLVED (core) | prlimit fail-closed; explicit bwrap validated; tier0 wall-clock bounded join | test_b10_* |
| B11 | invalidated lease blob read | RESOLVED | read_blob_authorized derives entitlement from canonical LEASED state | test_invalidated_attempt_loses_blob_read_immediately |

## Phase 6 (§10)
- O01 full projection rewrite per mutation: EVALUATED, deferred (correctness-first; _sync_projections inside atomic tx, rebuild oracle retained). O02 incremental replay cache exists with generation risk noted U1 — mitigated by CAS lock + snapshot replay; full versioned-cache redesign deferred. O03 duplicate reduction: partial (paginated snapshot replay removed 1M truncation; per-command _load_state_locked already incremental). O04 IMPLEMENTED (blocked-set precompute in compute_ready_task_ids). O05 IMPLEMENTED (sorted sweep, all-pairs reporting). O06-O09 partial (streaming bounded sandbox/HTTP; CAS chunked hashing already 64KiB in backup; indexed GC deferred). O10-O15 evaluated: sandbox streaming done (O15 core); zip/pdf lazy+cache deferred with rationale (single-blob PDFs, memory dominated by renderer). Benchmarks in final gates; complexity cost judged disproportionate for remaining items at current scale.

## Closure appendix — REMEDIATION_CLOSURE.md (B01–B42 exact crosswalk)

Baseline `4f1ea9d` (available locally; paired benchmark run recorded in
`docs/assurance/performance_closure.json`). Status per closure §1. Tests are
node names in the remediation/closure suites unless noted.

| ID | Pri | Status | Closure evidence (current tree) | Test(s) | Caveat |
|---|---|---|---|---|---|
| B01 | P0 | RESOLVED | CAS flock across stage/GC/erase/commit; snapshot pins block GC; reference closure exact | test_p1_01_cas_lock_blocks_cross_process_stage, test_orphaned_snapshot_pins_recovered_by_gc_live_pins_kept | — |
| B02 | P0 | RESOLVED | Shared digests survive backup/restore/quarantine/erasure suppression | test_p1_07_backup_restore_preserves_shared_digest_survivor, test_p1_04_* | — |
| B03 | P0 | RESOLVED | Journaled generation publish (prepared→committed), startup recovery in CasProtectedStore init | test_restore_process_death_recovers_previous_generation | Multi-rename per component; journal makes it recoverable, not single-rename atomic |
| B04 | P0 | RESOLVED | CAS lock + snapshot pins with owner pid/created_at; abandoned-pin recovery in GC; failed backup preserves previous | test_p1_09_*, test_orphaned_snapshot_pins_* | PID-liveness assumes same host |
| B05 | P1 | RESOLVED | Paginated snapshot replay, no 1M cap | test_p1_13_replay_covers_beyond_legacy_limit (page_size=2) | >1M-event run not executed (cost); pagination proven at reduced limit |
| B06 | P1 | RESOLVED | Full 14-table projection verification in one read snapshot incl. gate verdicts | test_p1_14_* | — |
| B07 | P1 | RESOLVED | Erasure union on rebuild; U2 horizon policy (below) | test_p1_11_*, test_u2_* | Fresh target needs horizon or explicit ack |
| B08 | P0 | RESOLVED | REPORT_READ scoped authorization on all report queries, real HTTP | test_a1_*, test_remote_overview_parity_and_scope_denial | — |
| B09 | P0 | RESOLVED | Blob read bound to referencing report / active lease | test_a3_*, test_invalidated_attempt_loses_blob_read_immediately | — |
| B10 | P0 | RESOLVED | Dedup v2 actor-bound; replay reauthorizes exact scope/op/risk/role (`authorize_dedup_replay`) | test_dedup_bound_to_actor_and_rechecks_grant_liveness, test_dedup_replay_requires_exact_capability_not_any_live_grant, test_dedup_table_migration_* | — |
| B11 | P0 | RESOLVED | Submit/heartbeat require att.actor_ref == actor (unbound legacy rejected) | test_b7_* (foreign submit), closure lease tests | Legacy unbound attempts must be reissued (C2) |
| B12 | P0 | RESOLVED | Verified requires bound artifacts + pinned plugin; finalization requires durable G3/G4 | test_b7_*, test_finalize_requires_durable_g3_g4_pass_verdicts | G2 evaluator exists; per-attempt G2 recording is manual via RECORD_GATE_VERDICT |
| B13 | P1 | RESOLVED | Continuous heartbeat thread during plugin execution | test_worker_heartbeats_continuously_during_long_plugin | — |
| B14 | P1 | RESOLVED | Durable lease events (actor/expiry/spec_sha/plugin), startup sweep | test_lease_survives_runtime_restart_and_expires_durably | — |
| B15 | P1 | RESOLVED | Deterministic scope/op/expiry-filtered role resolution | test_a7_* | — |
| B16 | P1 | RESOLVED | Bounded streaming body (413) + purpose-specific staging authorization | test_a10_*, test_staging_requires_capability_specific_grant, test_remote_overview_* | Sync command handlers run in FastAPI threadpool |
| B17 | P1 | RESOLVED | Streaming capped sandbox readers; tier-0 cooperative cancel + poisoned roots + abandoned cap | test_sandbox_retained_output_is_bounded_under_flood, test_tier0_cooperative_cancellation_stops_handler, test_tier0_unstoppable_handler_poisons_attempt_root, test_bubblewrap_* | Unstoppable in-process thread cannot be killed; bounded by cap + documented |
| B18 | P1 | RESOLVED | Real uvicorn TLS listener; single-principal token binding enforced at startup | test_mcp_http_real_tls_and_bearer_auth (real handshake), test_mcp_http_passes_host_port_and_auth | Multi-principal MCP refused (documented limitation) |
| B19 | P1 | RESOLVED | Remote overview over HTTP transport with local parity | test_remote_overview_parity_and_scope_denial | — |
| B20 | P0 | RESOLVED | Report-scoped events, sensitive-key redaction, count+byte budgets | test_overview_is_report_scoped_with_continuation_cursor, test_remote_overview_* | — |
| B21 | P0 | RESOLVED | Fingerprint + spec_sha256 + plugin pin verified at claim/submit | test_b5_* | — |
| B22 | P0 | RESOLVED | Unified event-first erasure + startup reconciliation + U2 horizon | test_p1_05_*, test_a8_*, test_u2_* | See U2 caveat |
| B23 | P0 | RESOLVED | FINALIZE_REPORT requires durable G3+G4 PASS (deterministic/human-review) bound to revision + package digest; adapter cross-checks staged sha | test_finalize_requires_durable_g3_g4_pass_verdicts, test_gate_verdict_stale_or_foreign_cannot_finalize, test_g5_* | G0/G1/G2/G6 evaluators exist; G6 is release-target scoped, not per-report |
| B24 | P1 | RESOLVED | Empty OOP spec rejected | test_oop_empty_spec_is_failed_not_verified | — |
| B25 | P1 | EXTERNAL_BLOCKER | External-dialect execution never faked: BLK-TOOLS-EXTERNAL; SQLite typed cells only for sqlite dialect | test_db_external_binary_presence_is_not_execution_proof, test_db_empty_spec_rejected_and_cells_keep_types | Matching external DBMS execution unavailable in this environment |
| B26 | P1 | RESOLVED | Empty VLSM rejected; simulator evidence content required | test_cn_empty_vlsm_plan_never_passes, test_cn_boolean_attestation_* | External simulator tools remain blockers where required |
| B27 | P1 | RESOLVED | Embedded-program check via FontDescriptor FontFile* (pdfminer, Type0 descendants) | test_verifier_font_check_uses_fonts_actually_in_pdf, test_verifier_font_embedding_descriptor_semantics, test_verifier_embedded_font_detection_on_real_pdf | — |
| B28 | P1 | RESOLVED | PDF/SVG parity (incl. empty SVG = error), viewBox, vertical body bounds for words/images/tables, anchor-unavailable = error | test_verifier_detects_pdf_svg_page_count_mismatch, test_verifier_anchor_check_fails_when_no_elements | Anchor identity is geometry-proximity (Typst SVG carries no semantic ids) |
| B29 | P1 | RESOLVED | CLI produce = labeled candidate (verified=false), G4 verdict recorded, no FINALIZE claim | test_cli_produce_* (updated contract), test_m4 e2e | Candidate sections are state-derived templates; academic verification is G3 path via SDK/claims |
| B30 | P1 | RESOLVED | SDK produce stages in isolation, gates + durable verdicts before publish; prior outputs survive failure | SDK staging path (code), test_zip_packager_failure_preserves_previous_archive | Per-file atomic replace; crash between PDF/ZIP replace can mix pair (documented) |
| B31 | P0 | RESOLVED | Opaque-ID validation at creation for all path-adjacent IDs; produce looks up canonical state first | CREATE_REPORT/CREATE_WORKSPACE validation in decisions | Legacy IDs in existing DBs were validated at creation |
| B32 | P1 | RESOLVED | Reserved renderer paths rejected; isolated per-build dirs | test_typst_asset_staging_cannot_overwrite_internal_template | — |
| B33 | P0 | RESOLVED | Delegated grant subset (scope/ops/risk/expiry/role privilege) | test_a5_* | — |
| B34 | P0 | RESOLVED | Lease-state-derived blob read entitlement; invalidated loses access immediately | test_invalidated_attempt_loses_blob_read_immediately | — |
| B35 | P0 | RESOLVED | ATTACH verified only for authority role + deterministic/independent-review verifier_type | test_b8_* (updated contract) | — |
| B36 | P1 | RESOLVED | IR fail-closed on empty/unknown/erased/foreign refs | test_ir_*_fails_closed_with_empty_registry | — |
| B37 | P1 | RESOLVED | Canonical manifest keys, digest/prefix/containment validation | test_p1_12_* | Windows-drive member paths: zip packager writes fixed archive names (no host paths) |
| B38 | P1 | RESOLVED | Sweep pops only after successful reconciliation; startup sweep | test_lease_survives_* | — |
| B39 | P1 | RESOLVED | Worker CLI exit-code matrix | test_worker_exit_code_matrix | — |
| B40 | P1 | RESOLVED | Spec-bearing intents require plugin_id+hash pin at ISSUE; claim rejects unbound/mismatched | ISSUE pin checks in decisions; worker mismatch refusal in runner | Legacy unbound intents must be reissued |
| B41 | P0 | RESOLVED | Backup destination collision guard (same/ancestor/descendant) | test_p1_09_* | Symlink aliases resolved via Path.resolve() |
| B42 | P1 | RESOLVED | Owner-only dirs/files; legacy blobs normalized 0o400 on CAS open | test_p1_15_* | — |

Additional observations: SQL paren-in-literals/comments — scanner (test_db_static_paren_check_ignores_strings_and_comments). DB default SELECT 1 removed. Windows-drive ZIP member paths — packager uses fixed internal names only.

### Legacy policy (C2, §15)
Historical events preserved verbatim. Current acceptance is stricter than
historical assertion: unbound-actor attempts cannot heartbeat/submit; VERIFIED
tasks without bound artifacts/evidence cannot finalize; spec-bearing intents
without plugin pins cannot be claimed (reissue required); legacy dedup rows
without recoverable actor (``''``) can never replay; ATTACH without
deterministic/independent-review verifier_type is unverified. Nothing is
rewritten or deleted; replay of mixed-schema logs remains deterministic
(new fields optional via ``.get``).

### U1/U2 disposition (C3)
- U1 RESOLVED: durable ``storage_identity`` in storage_meta keys both the
  sqlite incremental cache and the service read cache (identity+watermark).
  External replacement with a different generation now invalidates.
- U2 RESOLVED-BY-POLICY: fresh-target restore without a trusted erasure
  horizon (position ≥ snapshot) is refused unless the caller explicitly
  passes ``fresh_target_erasure_ack``. Horizon erasures union into
  suppression/barriers. Absence of horizon is never treated as proof.

## REG-01–REG-15 traceability (closure §6)

| REG | Tests (node names) | Status |
|---|---|---|
| REG-01 | test_p1_01_cas_lock_blocks_cross_process_stage | PASS |
| REG-02 | test_p1_07_*, test_p1_04_*, test_u2_* | PASS |
| REG-03 | test_p1_09_*, test_p1_10_*, test_p1_11_*, test_restore_process_death_recovers_previous_generation, test_orphaned_snapshot_pins_* | PASS |
| REG-04 | test_a1_*, test_a2_*, test_a3_*, test_a5_*, test_remote_overview_parity_and_scope_denial, test_staging_requires_capability_specific_grant | PASS |
| REG-05 | test_dedup_bound_to_actor_and_rechecks_grant_liveness, test_dedup_table_migration_preserves_rows_on_reopen, test_dedup_replay_requires_exact_capability_not_any_live_grant | PASS |
| REG-06 | test_lease_survives_runtime_restart_and_expires_durably, test_submit_after_lease_expiry_is_rejected, test_invalidated_attempt_loses_blob_read_immediately | PASS |
| REG-07 | test_worker_heartbeats_continuously_during_long_plugin, test_tier0_cooperative_cancellation_* | PASS |
| REG-08 | test_b5_claim_rejects_stale_operation_fingerprint (+ plugin-pin claim checks in decisions) | PASS |
| REG-09 | test_b7_verified_requires_actor_binding_and_artifacts, test_b8_* | PASS |
| REG-10 | test_g5_rejects_stale_or_foreign_gate_verdicts, test_finalize_requires_durable_g3_g4_pass_verdicts, test_gate_verdict_stale_or_foreign_cannot_finalize | PASS |
| REG-11 | test_verifier_detects_pdf_svg_page_count_mismatch, test_verifier_font_check_uses_fonts_actually_in_pdf, test_verifier_anchor_check_fails_when_no_elements, test_verifier_embedded_font_detection_on_real_pdf | PASS |
| REG-12 | test_cn_empty_vlsm_plan_never_passes, test_cn_boolean_attestation_alone_is_not_simulator_evidence, test_db_empty_spec_rejected_and_cells_keep_types, test_oop_empty_spec_is_failed_not_verified | PASS |
| REG-13 | test_p1_14_projection_verification_detects_tampering, test_p1_13_replay_covers_beyond_legacy_limit, test_u1_same_watermark_generation_replacement_is_detected | PASS |
| REG-14 | test_overview_is_report_scoped_with_continuation_cursor, test_mcp_http_passes_host_port_and_auth, test_mcp_http_real_tls_and_bearer_auth, test_worker_exit_code_matrix, test_remote_overview_parity_and_scope_denial | PASS |
| REG-15 | test_a10_bounded_body_helper_rejects_oversized_stream, test_b10_tier0_handler_wall_clock_enforced, test_b10_missing_prlimit_fails_closed, test_bubblewrap_isolation_*, test_sandbox_retained_output_is_bounded_under_flood, test_tier0_unstoppable_handler_poisons_attempt_root | PASS |

## Closure §4: O01–O15 dispositions (detail: docs/assurance/performance_closure.md)

O01 REJECTED_WITH_MEASUREMENT · O02 OPEN · O03 OPEN · O04 IMPLEMENTED_AND_QUALIFIED ·
O05 IMPLEMENTED_AND_QUALIFIED · O06 OPEN · O07 REJECTED_WITH_MEASUREMENT ·
O08 OPEN · O09 OPEN · O10 OPEN (OCR EXTERNAL_BLOCKER) · O11 OPEN · O12 OPEN ·
O13 IMPLEMENTED_AND_QUALIFIED (CLI startup 5289ms→1784ms) ·
O14 IMPLEMENTED_AND_QUALIFIED · O15 IMPLEMENTED_AND_QUALIFIED.
Raw data: docs/assurance/performance_closure.json. Paired baseline means in
performance_closure.md (baseline itself fails parallel benchmark correctness).

## Independent review rounds (§16/§7) — FIXED/PARTIALLY summary

Fresh-context reviewer (static-only harness; no execution), 3 rounds on
frozen candidates `349ebda4…` → `2158e652…` → `f4733b80…`, plus final
delta fixes after round 3 verified by executing tests.

- Round 1: CRIT-01..05, IMP-01..15, MIN-01..09.
- Fix pass 1: CRIT-02/04 fully; CRIT-01/03/05 + IMP-01..08/10/12..14 partially→substantially.
- Round 2 (re-review): CRIT-02/04 FIXED; NEW-01 (backup journal empty-name), NEW-02 (claim exception contract), NEW-03 (IMP-08 overbroad) raised.
- Fix pass 2: NEW-01/02/03 fixed with RED→GREEN tests; IMP-04 schema validation, IMP-05 orphan-WAL restore, IMP-13 all-tier cap, MIN-06, IMP-14 totals, dedup verdict rechecks.
- Round 3: NEW-01/02/03 FIXED, IMP-05/13 + MIN-06 FIXED, IMP-04/14 PARTIALLY (minor residuals), one new Important (NEW-A finalize-replay idempotency regression) → fixed with executing regression test (`test_finalize_dedup_retry_after_success_is_idempotent`), plus NEW-B (journal empty names fail closed) and NEW-C (SDK totals fields).

### Rulings (residual risk accepted explicitly)

- Ruling CRIT-01 residual: within the single-authority model, a holder of a
  verifier/system grant (or the in-process issuance path) is trusted to
  have evaluated; the authority cannot prove evaluation ran. Mitigations:
  role restriction, separation of duties at finalize, method binding.
  Cost if wrong: a compromised verifier credential can forge verdicts.
- Ruling CRIT-03 residual: executor honesty is attested, not observable;
  authority stamps the pinned identity into claim/submit events and honest
  WorkerRuntime refuses mismatches. A raw client running different code
  while declaring the pin is undetectable in principle.
- Ruling CRIT-05 residual: `independent_human_review` remains a
  payload-asserted type for human roles; deterministic claims are reserved
  to verifier/system roles and separation applies at finalize.
- Ruling IMP-11: PDF/SVG/ZIP publication is per-file atomic with ZIP last
  as commit marker; a crash between replaces can mix generations. True
  multi-file atomicity needs a directory-pointer scheme incompatible with
  explicit output paths.
- Ruling MIN-01: loopback MCP without token remains allowed (local trusted
  boundary, documented); non-loopback always requires TLS + bearer.
- Ruling IMP-14: overview tasks are essential and never truncated;
  gaps/decisions truncate from the end with totals + truncated flag.
- Ruling coverage: zero-task coverage_ratio remains 1.0 (existing contract).

## §17 verdict table (closure §8)

| Criterion | Verdict | Evidence |
|---|---|---|
| §17.1 B-ID traceability | PASS | B01–B42 table above; B25 EXTERNAL_BLOCKER (external DBMS execution unavailable, false-success eliminated) |
| §17.2 O01–O15 | FAIL | O02/O03/O06/O08/O09/O10/O11/O12 OPEN (measured, not implemented) |
| §17.3 Regression tests | PASS | Closure suites per B-ID/REG; 128 tests green |
| §17.4 REG-01–15 | PASS | REG matrix above (anchor-identity caveat in REG-11) |
| §17.5 Quality gates | PASS | Fresh: lock, ruff, format, basedpyright 0 errors, lint-imports, pytest 128, sphinx -W clean, pip-audit clean, uv build + wheel smoke |
| §17.6 No unresolved internal P0/P1 | PASS | No known correctness/security/durability P0/P1 open; performance OPENs tracked under §17.2, B25 external |
| §17.7 No unqualified regression | PASS | Paired baseline vs candidate (performance_closure.md); all within pre-existing budgets |
| §17.8 Docs/CI consistency | PASS | MANUAL Part 6, SECURITY, ARCHITECTURE §6, CHANGELOG, assurance docs; .github/workflows/quality.yml validated locally (all steps executed locally), remote run UNVERIFIED (no push authorized) |
| §17.9 Performance qualification | UNVERIFIED | Scaling measured for replay/projection/DAG/VLSM/CAS/GC/CLI/MCP; >1M replay, worker-concurrency tiers, and p99 not qualified |
| §17.10 Fresh-context audit | PASS | 3 reviewer rounds on frozen candidates; final-round Critical/Important surface clean after fixes (reviewer static-only; execution evidence from implementer suite) |

Overall: **PARTIALLY_VERIFIED** (not COMPLETE): §17.2 FAIL, §17.9
UNVERIFIED, B25 external blocker, and single-authority residuals above.
