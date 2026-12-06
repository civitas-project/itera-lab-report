# ITERA Lab Report — Autonomous Remediation & Performance Engineering Directive

## 1. Mission

Perbaiki seluruh bug, kelemahan arsitektural, inkonsistensi implementasi, celah keamanan, dan peluang optimasi yang ditemukan dalam repository:

https://github.com/civitas-project/itera-lab-report

Reference audit commit:

`4f1ea9daa93c248f9d247c5febe8ad0039a53372`

Cakupan awal:

- B01–B42: Bug dan kelemahan implementasi.
- O01–O15: Peluang optimasi.
- REG-01–REG-15: Regression assurance.
- Seluruh temuan tambahan yang terbukti selama implementasi.

Audit sebelumnya merupakan baseline investigasi, bukan sumber kebenaran absolut. Validasi setiap temuan terhadap source code aktual sebelum menetapkan status dan melakukan perubahan.

Tujuan akhir bukan sekadar membuat test suite lulus, melainkan memastikan implementasi benar-benar memenuhi invariant arsitektural, keamanan, correctness akademik, durability, dan efisiensi resource.

## 2. Non-Negotiable Engineering Principles

Pertahankan fondasi berikut:

- Python 3.14.
- uv sebagai package manager.
- Ruff sebagai linter dan formatter.
- BasedPyright sebagai static type checker.
- Hexagonal Architecture.
- Functional Core.
- Event Sourcing.
- Single Transaction Authority.
- Content-Addressed Storage.
- Deterministic-first execution.
- Local-first operation.
- Fail-closed security.
- Evidence-bound verification.

Jangan melakukan rewrite menyeluruh, migrasi bahasa, pergantian framework, atau penambahan dependency tanpa kebutuhan teknis yang terbukti.

Gunakan solusi paling sederhana yang memenuhi seluruh invariant.

Prioritas keputusan:

```text
Correctness
    > Security & Data Integrity
    > Durability & Recoverability
    > Maintainability
    > Resource Efficiency
    > Performance
    > Implementation Convenience
```

Performance optimization tidak boleh melemahkan correctness, durability, isolation, authorization, reproducibility, atau verification.

## 3. Autonomous Execution Protocol

Kerjakan secara mandiri dari awal hingga seluruh scope yang memungkinkan selesai.

Jangan berhenti hanya karena:

- Satu fase selesai.
- Satu kelompok test lulus.
- Implementasi utama selesai tetapi regression coverage belum lengkap.
- Ditemukan masalah baru.
- Diperlukan perubahan lintas modul.
- Diperlukan migrasi schema yang dapat dilakukan secara aman.

Gunakan siklus berikut untuk setiap kelompok permasalahan:

```text
Inspect
  -> Establish invariant
  -> Reproduce violation
  -> Identify root cause
  -> Implement correction
  -> Verify regression
  -> Verify neighboring invariants
  -> Record evidence
  -> Continue
```

Gabungkan temuan yang memiliki akar permasalahan sama. Jangan membuat patch terpisah apabila satu perubahan fundamental dapat menyelesaikan beberapa bug secara konsisten.

Jika menemukan blocker eksternal, dokumentasikan dan lanjutkan pekerjaan independen lainnya.

Jangan mengklaim suatu masalah selesai hanya berdasarkan perubahan source code.

## 4. Phase 0 — Repository Grounding

Sebelum mengubah implementasi:

1. Identifikasi branch, commit, working tree, dan perubahan lokal.
2. Baca dokumentasi arsitektur, ADR, kontrak domain, persistence schema, dan konfigurasi pengujian.
3. Identifikasi invariant aktual dan dependency antar-subsystem.
4. Jalankan baseline quality checks sesuai kemampuan environment.
5. Catat kegagalan yang sudah ada sebelum perubahan.
6. Validasi audit findings terhadap implementasi aktual.
7. Identifikasi temuan duplikat, temuan yang sudah diperbaiki, dan false positive.

Jangan menghapus atau menimpa perubahan pengguna yang tidak terkait.

Gunakan hasil pengukuran aktual. Jangan menggunakan angka benchmark dari audit sebelumnya sebagai hasil benchmark independen.

Untuk menjaga efisiensi context, buat satu remediation ledger ringkas dengan format:

```text
ID | Root cause | Status | Evidence | Regression test
```

Status yang diperbolehkan:

- OPEN
- CONFIRMED
- IN_PROGRESS
- RESOLVED
- FALSE_POSITIVE
- ALREADY_RESOLVED
- EXTERNAL_BLOCKER

FALSE_POSITIVE dan ALREADY_RESOLVED wajib memiliki bukti.

## 5. Phase 1 — Transactional Persistence & Data Integrity

Scope: B01–B07, B22, B37, B41, B42.

### 5.1 CAS publication and garbage collection

Perbaiki seluruh race condition antara:

- Blob staging.
- Blob publication.
- Reference registration.
- Garbage collection.
- Erasure.
- Integrity verification.
- Quarantine.
- Backup.

Single Transaction Authority harus berlaku pada seluruh proses yang mengakses storage yang sama, bukan hanya thread dalam satu runtime.

Gunakan mekanisme koordinasi lintas proses yang sesuai dengan deployment model aktual.

Pastikan:

- GC tidak menghapus blob yang sedang dipublikasikan.
- GC tidak menggunakan stale liveness information.
- Blob yang masih memiliki live reference tidak dihapus.
- Physical deletion memiliki recovery semantics yang jelas.
- Crash tidak menghasilkan committed reference tanpa blob yang valid.
- Quarantine tidak merusak reference lain secara tidak terkendali.
- Staged files tidak dihapus selama masih aktif diproses.

Jangan mengandalkan process-local lock sebagai satu-satunya consistency boundary.

### 5.2 Reference-aware erasure

Satukan logical erasure, persistent erasure barrier, dan physical reclamation dalam satu recoverable lifecycle.

Pertahankan deduplikasi CAS tanpa mengorbankan valid reference lain.

Penghapusan reference tidak boleh otomatis menghapus shared physical blob yang masih diperlukan.

Pastikan:

- Erased reference tidak dapat dibaca kembali.
- Backup restore tidak dapat mengaktifkan kembali erased reference.
- Erasure barrier tetap bertahan setelah crash.
- Event replay, projection, dan CAS metadata memberikan interpretasi erasure yang konsisten.
- Akses lintas workspace terhadap erasure ditolak.
- Permission storage sensitif dibatasi.

Bedakan logical erasure dari secure physical deletion. Jangan menjanjikan penghapusan fisik permanen apabila filesystem, hardware, atau backup eksternal tidak memberikan jaminan tersebut.

### 5.3 Consistent backup and failure-atomic restore

Backup harus merepresentasikan snapshot konsisten antara SQLite dan CAS.

Implementasikan mekanisme yang memastikan:

- Setiap live reference dalam snapshot memiliki blob yang valid.
- Blob yang dibutuhkan snapshot tidak dapat dihapus selama backup.
- Backup tidak memasukkan data yang tidak diizinkan.
- Shared digest tetap tersedia untuk live reference.
- Manifest memiliki canonical path dan digest validation.
- Backup destination tidak bertabrakan dengan live data directory.
- Backup lama yang valid tidak rusak karena kegagalan pembuatan backup baru.

Restore harus menggunakan isolated staging atau mekanisme recoverable publication yang setara.

```text
Validate backup
    -> Prepare isolated restored state
    -> Apply erasure barriers
    -> Validate reference closure
    -> Verify projections
    -> Publish restored state
    -> Recover or clean previous generation
```

Crash pada setiap tahap harus meninggalkan state yang dapat dipulihkan.

Tangani SQLite WAL, active connections, cache invalidation, dan concurrent writers secara eksplisit.

### 5.4 Canonical state and projection consistency

Hilangkan silent replay truncation.

Canonical replay harus mencakup seluruh event hingga snapshot watermark yang ditetapkan.

Verifikasi projection harus mencakup seluruh tabel dan field yang relevan secara semantik, termasuk erasure barriers.

Gunakan consistent read snapshot agar hasil verifikasi tidak tercampur dengan perubahan konkuren.

Tambahkan fault injection dan deterministic concurrency regression tests.

## 6. Phase 2 — Authorization & Security Enforcement

Scope: B08–B11, B15–B18, B20, B31, B33–B34.

### 6.1 Unified authorization boundary

Seluruh interface harus menggunakan kebijakan authorization yang konsisten.

```text
Authenticated identity
    -> Actor role
    -> Target resource
    -> Scope
    -> Capability
    -> Risk
    -> Policy
    -> Authorization decision
```

Authentication saja tidak memberikan hak membaca atau mengubah resource.

Terapkan authorization pada:

- Report queries.
- Task, gap, dan decision queries.
- Protected blob reads dan staging.
- Event deltas.
- Worker endpoints.
- Raw command submission.
- Grant issuance dan revocation.
- Finalization dan erasure.

Resource ownership harus dapat ditentukan secara authoritative.

Jangan menggunakan keberadaan sembarang grant aktif sebagai bukti akses terhadap resource tertentu.

Grant delegation tidak boleh memperluas kewenangan issuer, kecuali melalui explicit trusted administrative authority.

Role resolution harus deterministik, scope-aware, dan sesuai dengan identitas yang terautentikasi.

### 6.2 Secure idempotency

Command deduplication harus terikat pada:

- Authenticated principal.
- Canonical scope.
- Command identity.
- Command semantics.
- Applicable authorization policy.

Cached command result tidak boleh menjadi jalur bypass authorization.

Pertahankan legitimate idempotent retry tanpa menjalankan side effect berulang.

### 6.3 Filesystem and transport security

Validasi opaque IDs sebelum menggunakannya sebagai filesystem path.

Terapkan:

- Path containment.
- Archive member normalization.
- Platform-independent path validation.
- Reserved path protection.
- Symlink-aware filesystem handling.
- Bounded request body.
- Bounded metadata.
- Structured validation errors.

Verifikasi MCP HTTP benar-benar menerapkan konfigurasi host, port, authentication, dan TLS yang dideklarasikan.

Jangan menganggap validasi konfigurasi identik dengan enforcement runtime.

### 6.4 Resource isolation

Jangan membaca seluruh request atau subprocess output sebelum menerapkan resource limits.

Gunakan bounded streaming dan backpressure jika diperlukan.

Pastikan resource limits mencakup penggunaan resource aktual yang menjadi tanggung jawab sandbox, bukan hanya ukuran satu file atau satu proses.

Bedakan trusted plugin adapter dari untrusted execution payload.

Jangan mengklaim plugin handler terisolasi jika handler tersebut sebenarnya berjalan langsung pada host process.

## 7. Phase 3 — Durable Execution & Worker Correctness

Scope: B12–B14, B21, B35, B38–B40.

### 7.1 Durable lease lifecycle

Lease harus memiliki authoritative lifecycle yang dapat dipulihkan setelah restart.

Minimal mengikat:

- Operation ID.
- Attempt ID.
- Actor identity.
- Worker identity.
- Fence token.
- Lease expiration.
- Input fingerprint.
- Specification digest.
- Plugin pin.
- Expected revision.

Claim, heartbeat, expiration, invalidation, reconciliation, dan submission harus memiliki semantics yang konsisten.

Pastikan:

- Claim retry tidak mengaktifkan kembali lease yang sudah tidak sah.
- Actor lain tidak dapat menyelesaikan attempt hanya karena mengetahui fence token.
- Lease expiry tidak kehilangan reconciliation intent.
- Invalidation langsung membatalkan entitlement yang terkait.
- Heartbeat berlangsung selama pekerjaan, bukan hanya setelah pekerjaan selesai.
- Authority restart tidak menghilangkan kemampuan recovery.
- Stale worker tidak dapat memublikasikan hasil.
- Non-idempotent operation tidak diulang tanpa reconciliation yang sah.

### 7.2 Operation specification integrity

Operation yang diterbitkan harus terikat pada input fingerprint dan specification yang sama.

Jika input berubah:

- Operation intent lama menjadi tidak valid, atau
- Operation tersebut harus direvisi melalui explicit authoritative transition.

Jangan menggunakan specification lama dengan fingerprint baru.

Bind plugin identity, version, capability, dan provenance terhadap operation.

Plugin yang dipilih worker harus sesuai dengan authoritative execution contract.

### 7.3 Evidence-bound outcome

Task tidak boleh memperoleh status VERIFIED hanya berdasarkan string outcome yang dikirim worker.

Verified outcome wajib didukung oleh evidence yang relevan dengan execution contract.

Gunakan model konseptual berikut, sesuaikan dengan struktur domain aktual:

```text
VerifiedOutcome
├── Operation identity
├── Attempt identity
├── Fence token
├── Input fingerprint
├── Specification digest
├── Plugin identity
├── Artifact references
├── Artifact digests
├── Verification verdict
├── Verifier identity
└── Target revision
```

Publication artifact, recording outcome, dan state transition harus atomic secara semantik serta recoverable.

Diagnostics dan artifact references tidak boleh hilang di antara worker, transport, authority, dan event store.

Staged artifact yang diterima harus menjadi durable reference sebelum task dinyatakan VERIFIED.

Jangan mempercayai caller-supplied verification flags sebagai bukti independen.

Worker CLI harus mengembalikan exit code yang mencerminkan execution result.

## 8. Phase 4 — Academic Correctness & Finalization

Scope: B23–B30, B32, B36.

### 8.1 Verification gate integrity

Pastikan G0–G6 memiliki enforcement yang sesuai dengan kontrak dan invariant masing-masing.

Finalization harus memverifikasi bahwa seluruh verdict yang diwajibkan:

- Benar-benar tersedia.
- Dihasilkan oleh verifier yang sah.
- Terikat pada target yang benar.
- Terikat pada revision yang benar.
- Terikat pada input dan artifact digest yang benar.
- Belum invalidated.
- Tidak dapat digunakan ulang untuk artifact atau revision lain.

Raw command submission tidak boleh melewati verification gates.

Pisahkan candidate, verified, accepted, dan finalized state secara semantik.

### 8.2 Semantic IR validation

Pastikan seluruh claim, figure, evidence, dan extension memiliki reference integrity.

Empty reference registry tidak boleh secara diam-diam menonaktifkan validation yang diwajibkan.

Bedakan secara eksplisit:

- Structural validation.
- Referential validation.
- Semantic validation.
- Academic grounding verification.

Validasi yang bergantung pada data eksternal harus menghasilkan blocker yang eksplisit apabila data tidak tersedia.

### 8.3 Course plugin correctness

Computer Networks:

- Tolak empty atau malformed VLSM plan jika plan diwajibkan.
- Validasi subnet, capacity, overlap, dan wildcard.
- Bind simulator evidence terhadap report dan input yang benar.
- Jangan menganggap boolean attestation sebagai bukti simulator yang valid.

Database:

- Tolak spesifikasi kosong yang menghasilkan false success.
- Gunakan dialect-aware SQL validation.
- Hindari naive parentheses counting pada string dan comment.
- Bedakan SQLite execution dari MySQL/PostgreSQL execution.
- Keberadaan executable tidak membuktikan DBMS execution.
- Tangani truncated, malformed, atau oversized query result.
- Jangan menghilangkan tipe data secara tidak perlu.

Object-Oriented Programming:

- Tolak empty execution specification.
- Validasi capability-specific requirements.
- Bedakan UML generation, Java compilation, execution, dan behavioral correctness.
- Jangan menganggap exit code 0 sebagai bukti program memenuhi seluruh requirement.
- Tangani resource limits dan packaging source files secara konsisten.

### 8.4 Document verification

Verifikasi artifact aktual, bukan sekadar konfigurasi renderer.

Pastikan:

- PDF dan SVG memiliki page count yang konsisten.
- Page dimensions benar.
- Font yang diwajibkan benar-benar digunakan dan tertanam sesuai kebijakan.
- Anchor verification mengidentifikasi target semantik yang benar.
- Horizontal dan vertical overflow diperiksa.
- Figure, image, dan table bounds diperiksa.
- Placeholder, malformed content, dan missing evidence ditangani.
- Seluruh page yang membutuhkan verifikasi benar-benar diperiksa.

Ketiadaan verifier atau ketidakmampuan melakukan pemeriksaan wajib harus menghasilkan explicit blocker.

Jangan mengklaim verifikasi institusional penuh jika template, font, logo, atau dokumen resmi belum tersedia.

### 8.5 Canonical report production

Perbaiki CLI produce sehingga menggunakan canonical report, course configuration, task state, dan evidence aktual.

Jika demonstration workflow tetap diperlukan, pisahkan secara eksplisit dari production workflow.

Hilangkan hardcoded academic metadata pada jalur production.

Gunakan isolated build workspace.

Asset staging tidak boleh menimpa internal template atau renderer resources.

PDF dan ZIP hanya boleh dipublikasikan sebagai accepted artifact setelah seluruh gate yang diwajibkan lulus.

Gunakan failure-atomic output publication agar kegagalan tidak merusak accepted artifact sebelumnya.

## 9. Phase 5 — Interface Conformance

Scope: B19 dan seluruh cross-interface inconsistencies.

Pastikan CLI, TUI, MCP, local SDK, remote SDK, dan Authority HTTP memiliki semantics yang konsisten untuk capability yang sama.

Verifikasi:

- Command acceptance.
- Authentication.
- Authorization.
- Revision conflicts.
- Query visibility.
- Diagnostic mapping.
- Exit code.
- Retry behavior.
- Event pagination.
- Cancellation.
- Unknown outcome handling.

Implementasikan remote query path tanpa ketergantungan terhadap local bundle.

Report overview harus report-scoped, revision-consistent, dan menyediakan continuation cursor yang tidak melewatkan event.

Jangan menambahkan fitur interface baru sebelum parity capability yang sudah dideklarasikan terpenuhi.

## 10. Phase 6 — Advanced Performance Engineering

Scope: O01–O15.

Mulai fase ini setelah correctness-critical invariants stabil.

### O01 — Incremental projection maintenance

Ganti full projection rewrite per mutation dengan transactional incremental projection updates.

Full rebuild tetap tersedia sebagai recovery mechanism dan independent verification oracle.

### O02 — Incremental canonical replay

Gunakan versioned state cache dan event delta untuk runtime hot paths.

Pastikan cache consistency terhadap:

- Concurrent mutation.
- Transaction rollback.
- Restart.
- Restore.
- Database generation change.
- Projection watermark.

### O03 — Efficient state reduction

Kurangi duplicate reduction dan unnecessary full collection copying.

Gunakan batch reduction, transaction-local builders, atau structural sharing apabila manfaatnya terbukti.

Pertahankan deterministic functional semantics.

### O04 — Indexed DAG operations

Optimalkan:

- Forward dan reverse adjacency.
- Task-to-blocker lookup.
- Task-to-attempt lookup.
- Readiness evaluation.
- Cycle detection.
- Selective invalidation.

Hindari global scan ketika perubahan hanya memengaruhi subset graph.

### O05 — VLSM overlap detection

Evaluasi penggunaan sorted interval sweep sebagai pengganti pairwise comparison.

Pertahankan diagnostic semantics, termasuk kebutuhan melaporkan seluruh pasangan overlap jika diwajibkan.

### O06–O09 — Persistence and CAS efficiency

Implementasikan berdasarkan profiling:

- Streaming hashing.
- Chunked IO.
- Elimination of redundant reads.
- Digest reuse yang aman.
- Shorter write-lock duration.
- Indexed garbage collection candidates.
- Bounded sweep.
- Keyset pagination.

Jangan melemahkan integrity verification atau crash safety untuk memperoleh peningkatan benchmark.

### O10 — Adaptive PDF ingestion

Gunakan lazy rendering, bounded page processing, page-level caching, dan adaptive OCR.

Pertahankan source provenance serta coverage diagnostics.

### O11 — Deterministic rendering cache

Gunakan cache key yang mencakup seluruh input relevan:

- Semantic IR.
- Template version dan digest.
- Asset digests.
- Font configuration.
- Renderer version.
- Applicable rendering configuration.

Cache hit tidak boleh mengembalikan stale atau unverified artifact.

### O12 — Streaming packaging

Kurangi peak memory melalui streaming ZIP assembly, hashing, dan verification.

Pertahankan deterministic archive ordering dan privacy exclusion.

### O13 — Lazy initialization

Hindari menginisialisasi seluruh adapter, plugin, dan persistence subsystem untuk command yang tidak membutuhkannya.

Ukur CLI cold-start dan warm-start latency.

### O14 — Context-efficient MCP

Gunakan:

- Report-scoped context.
- Bounded event deltas.
- Explicit continuation cursor.
- Selective projection.
- Byte atau token-aware context budget.

Pertahankan evidence dan diagnostic penting. Jangan melakukan context truncation secara diam-diam.

### O15 — Resource-efficient isolation

Gunakan bounded process output, resource accounting, execution cancellation, dan cleanup.

Pastikan resource consumption tidak tumbuh tanpa batas terhadap workload yang dikendalikan pengguna.

### Optimization acceptance

Setiap optimasi harus memiliki:

- Baseline.
- Representative workload.
- Before/after measurement.
- Correctness-equivalence verification.
- Penilaian complexity dan maintenance cost.

Jika optimasi tidak memberikan manfaat material atau meningkatkan complexity secara tidak proporsional, dokumentasikan sebagai rejected optimization dengan evidence.

Jangan mengejar microbenchmark sambil mengorbankan performa end-to-end.

## 11. Phase 7 — Comprehensive Assurance

Tambahkan regression tests berdasarkan seluruh confirmed findings.

Minimal regression groups:

| ID | Invariant |
|---|---|
| REG-01 | Concurrent GC dan publication safety |
| REG-02 | Shared digest erasure correctness |
| REG-03 | Failure-atomic backup dan restore |
| REG-04 | Scoped resource authorization |
| REG-05 | Secure command deduplication |
| REG-06 | Durable lease recovery |
| REG-07 | Continuous lease heartbeat |
| REG-08 | Operation fingerprint consistency |
| REG-09 | Durable evidence-bound outcome |
| REG-10 | Revision-bound finalization verdict |
| REG-11 | Independent document verification |
| REG-12 | Capability-specific plugin correctness |
| REG-13 | Full projection equivalence |
| REG-14 | Cross-interface conformance |
| REG-15 | Bounded resource consumption |

Gunakan kombinasi:

- Unit tests.
- Integration tests.
- Property-based tests.
- Stateful model-based tests.
- Deterministic concurrency tests.
- Fault injection.
- Security regression tests.
- End-to-end tests.
- Performance benchmarks.

Concurrency tests harus menggunakan synchronization barriers atau deterministic scheduling apabila memungkinkan, bukan mengandalkan sleep yang menghasilkan flaky tests.

Fault injection harus mencakup setiap durability boundary yang kritis.

Jangan memodifikasi test hanya untuk menyembunyikan kegagalan implementasi.

## 12. Performance Qualification

Ukur workload yang representatif terhadap penggunaan aktual dan scaling behavior.

Parameter evaluasi:

- Event log size.
- Report count.
- DAG size dan density.
- Worker concurrency.
- CAS blob size.
- PDF page count.
- Peak RSS.
- CPU consumption.
- Storage amplification.
- WAL growth.
- Lock contention.
- Cold-start latency.
- Throughput.
- p50, p95, dan p99 latency.

Gunakan workload yang sama untuk membandingkan sebelum dan sesudah perubahan.

Laporkan hardware, OS, Python version, tool versions, dataset, dan measurement methodology.

Jangan membuat angka estimasi sebagai hasil benchmark aktual.

Dokumentasikan ketidakpastian dan workload yang belum diuji.

## 13. Quality Gates

Jalankan pemeriksaan yang berlaku dari repository, termasuk:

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

Sesuaikan perintah dengan konfigurasi repository aktual jika terjadi perubahan.

Gunakan targeted checks selama iterasi.

Jalankan broader regression checks pada subsystem boundary yang relevan.

Jalankan full qualification setelah seluruh perubahan terintegrasi.

Jangan menjalankan full test suite secara repetitif setelah setiap perubahan kecil apabila targeted tests mencukupi.

Jangan melewati final qualification untuk menghemat resource.

Tambahkan automated CI quality gates yang sesuai dengan hosting dan platform yang benar-benar tersedia.

## 14. Anti-Overengineering & Resource Governance

Dilarang:

- Menambahkan abstraction tanpa kebutuhan nyata.
- Membuat generic framework untuk satu kasus sederhana.
- Menambahkan service yang tidak diperlukan.
- Memperkenalkan distributed infrastructure hanya untuk mengatasi masalah lokal.
- Mengganti teknologi sebelum mengidentifikasi bottleneck.
- Menambahkan dependency untuk fungsi yang dapat diselesaikan secara sederhana dengan stack yang ada.
- Membuat dokumentasi redundan.
- Melakukan refactor kosmetik yang tidak berkaitan dengan remediation.
- Melakukan repeated repository-wide exploration tanpa informasi baru.
- Mengulang analisis masalah yang sudah memiliki evidence dan resolution.

Gunakan existing abstractions jika masih sesuai.

Utamakan direct implementation daripada speculative extensibility.

Jaga working context tetap ringkas melalui remediation ledger, targeted source inspection, dan evidence references.

Jangan membuat agent-specific orchestration framework sebagai bagian dari produk.

## 15. Schema Migration & Compatibility

Jika perubahan schema diperlukan:

- Buat migration yang dapat diverifikasi.
- Pertahankan existing data.
- Validasi legacy event compatibility.
- Uji upgrade dari schema sebelumnya.
- Dokumentasikan recovery dan rollback boundaries.
- Jangan menghapus historical events untuk menyederhanakan implementasi.
- Jangan mereset database pengguna sebagai solusi atas migration failure.

Jika invariant baru tidak dapat diterapkan terhadap historical state, gunakan explicit migration, reconciliation, atau compatibility policy.

Jangan menganggap historical VERIFIED state otomatis memenuhi verification contract baru.

## 16. Cross-Phase Audit

Setelah seluruh fase selesai, lakukan audit independen terhadap hasil implementasi.

Periksa interaksi berikut:

```text
Authorization × Deduplication
Authorization × Lease
Lease × Invalidation
Lease × Authority Restart
CAS × Garbage Collection
CAS × Backup
CAS × Erasure
Erasure × Restore
Replay × Projection
Cache × Restore
Worker × Evidence
Evidence × Finalization
Rendering × Packaging
Optimization × Correctness
```

Cari:

- Invariant violations.
- Race conditions baru.
- Deadlocks.
- Lost updates.
- Stale cache.
- Partial commits.
- Resource leaks.
- Silent failures.
- False-positive verification.
- Authorization bypass.
- Non-deterministic behavior.
- Performance regressions.

Jika audit menemukan masalah, kembali ke subsystem terkait, perbaiki akar masalah, dan verifikasi ulang.

## 17. Definition of Done

Remediation hanya dapat dinyatakan selesai jika:

1. B01–B42 memiliki resolution status dan supporting evidence.
2. O01–O15 telah dievaluasi dan diimplementasikan jika justified.
3. Seluruh confirmed bug memiliki regression coverage yang memadai.
4. REG-01–REG-15 telah diverifikasi atau memiliki blocker yang eksplisit.
5. Seluruh quality gate yang tersedia telah dijalankan.
6. Tidak terdapat unresolved internal P0/P1 finding yang diketahui.
7. Tidak terdapat regression yang diketahui akibat perubahan.
8. Architecture, implementation, contracts, dan documentation konsisten.
9. Benchmark aktual dan limitations dilaporkan secara transparan.
10. Cross-phase audit tidak menemukan unresolved critical invariant violation.

External blocker tidak boleh disamarkan sebagai PASS.

Jangan menandai pekerjaan COMPLETE hanya karena seluruh test yang dijalankan lulus.

## 18. Final Handover

Berikan laporan akhir ringkas dengan struktur:

```text
REMEDIATION REPORT

Commit / working tree:
Overall status:

Bug resolution:
  Resolved:
  Already resolved:
  False positives:
  Remaining:
  External blockers:

Optimization:
  Implemented:
  Rejected with evidence:
  Before / after measurements:

Assurance:
  Unit:
  Integration:
  Property:
  Concurrency:
  Fault injection:
  Security:
  End-to-end:
  Static analysis:
  Build:
  Benchmark:

Architecture changes:
Schema migrations:
Remaining risks:
Known limitations:
```

Sertakan lokasi source code, regression tests, serta evidence yang mendukung setiap resolution.

Jangan membuat commit, push, atau pull request kecuali diizinkan pengguna.

## 19. Execution Order

Execute immediately:

```text
Repository Grounding
    -> Persistence Integrity
    -> Authorization & Security
    -> Durable Execution
    -> Academic Correctness
    -> Interface Conformance
    -> Performance Engineering
    -> Comprehensive Assurance
    -> Cross-Phase Audit
    -> Final Handover
```

Do not stop at planning.

Do not stop at partial implementation.

Do not confuse passing tests with proven correctness.

Continue autonomously until all actionable scope is resolved, verified, or explicitly classified as blocked by evidence.

Preserve architectural integrity, minimize unnecessary complexity, and maximize verified engineering value per unit of resource consumed.
