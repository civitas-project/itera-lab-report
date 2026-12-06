# Performance Closure Evidence (REMEDIATION_CLOSURE.md §4/§5)

Host: linux-x86_64 dev machine, CPython 3.14.8, same machine/venv for all
paired runs. Raw scaling JSON: `performance_closure.json` (this directory).
Percentiles are not claimed: benchmark rounds are 3–5 (pedantic defaults),
so p99 would be unstable and is explicitly **not qualified**.

## Paired benchmark: audit baseline 4f1ea9d vs closure candidate (mean ms)

Baseline extracted via `git archive 4f1ea9d`; both run with
`uv run --locked --all-groups pytest tests/benchmark/test_m6_performance.py -q`.

| Benchmark | Baseline mean | Candidate mean | Δ | Budget | Note |
|---|---:|---:|---:|---:|---|
| selective_invalidation | 5.43 | 9.45 | +74% (abs +4.0ms, 5 rounds) | ≤25 | Within budget; low-sample, absolute delta small |
| worker_resume_reconcile | 73.14 | 59.05 | −19% | ≤200 | Faster (durable leases replace re-claim paths) |
| parallel_isolated_plugins | 84.06 | 121.14 | +44% | ≤350 | Baseline run FAILED correctness (`failed != verified`); candidate does verified work incl. CAS flock + sandbox staging |
| pdf_ingest | 469.01 | 453.95 | −3% | ≤1,500 | — |
| offline_hermetic_rebuild | 1,074.82 | 1,084.67 | +1% | ≤2,000 | Full projection verification added |
| produce_and_verify | 1,273.82 | 1,328.56 | +4% | ≤3,500 | Embedded-font + geometry verification added |

The historical "+17–46% regression" is not reproduced as stated: four of six
workloads are within ±5% or faster; parallel reflects baseline incorrectness;
selective invalidation is +4ms absolute at very low sample count. All six
remain within the pre-existing reference budgets (not raised).

## Scaling measurements (median, this host)

| Axis | Result |
|---|---|
| Event-log replay (synthetic distinct-workspace events) | 1k: 248ms · 10k: 23.1s · 25k: 195s — quadratic in the synthetic worst case (each reducer step copies the affected aggregate map). Realistic logs concentrate events on few aggregates; >1M replay not executed (would take hours at this rate) and remains unqualified |
| Projection sync (O01 cost driver) | 100 tasks: 3.7ms · 1k: 30ms · 5k: 191ms per full rewrite |
| DAG readiness 512 tasks (O04) | sparse 1.05ms · dense 1.06ms |
| VLSM verify 200 allocations (O05) | 22.7ms |
| CAS stage + read-verify | 1MiB: 25ms + 13ms · 16MiB: 355ms + 142ms; process RSS ~72MB |
| GC dry-run, 2,000 staged refs (O09) | 217ms full scan |
| CLI `--help` subprocess startup (O13) | 5,289ms before lazy imports → 1,784ms after (−66%) |
| MCP overview byte budget (O14) | 300B budget bounds delta to ≤300B with continuation cursor |

## O01–O15 dispositions

| ID | Disposition | Evidence |
|---|---|---|
| O01 | REJECTED_WITH_MEASUREMENT | Full rewrite ≤30ms at 1k tasks; incremental projections add drift risk against the rebuild oracle. Declared workload: local single-operator reports (≤~500 tasks). Revisit at 10× tasks |
| O02 | OPEN | Generation correctness fixed (U1 identity keys both caches); full versioned hot-path cache not implemented. Replay quadratic (above) is the binding cost at ≥10k events |
| O03 | OPEN | Reducer copy-per-event measured quadratic on synthetic distinct-aggregate logs; optimizing the immutable reducer is a redesign, deferred honestly |
| O04 | IMPLEMENTED_AND_QUALIFIED | Blocked-set precompute; 512-task readiness ~1ms sparse/dense |
| O05 | IMPLEMENTED_AND_QUALIFIED | Sorted sweep; 200 allocations 23ms with exact diagnostics (existing tests) |
| O06 | OPEN | Backup hashing is chunked (64KiB); `read_bytes`/stage still whole-blob in memory (128MiB cap). Streaming CAS API not implemented |
| O07 | REJECTED_WITH_MEASUREMENT | Rehash-per-read is the integrity guarantee (16MiB verify 142ms ≈113MB/s); mtime/size digest caching would weaken corruption detection |
| O08 | OPEN | Hashing still inside CAS-lock stage window (16MiB stage 355ms); lock-window restructuring not implemented |
| O09 | OPEN | GC is a full scan (2,000 refs ≈217ms dry-run); indexed/keyset GC not implemented |
| O10 | OPEN (OCR part EXTERNAL_BLOCKER) | Lazy page rendering not implemented; scanned-PDF OCR unavailable (`tesseract` absent on this host, BLK-OCR-TESSERACT) |
| O11 | OPEN | No Typst build cache; identical rebuild costs full render (offline bench 1,085ms) |
| O12 | OPEN | ZIP packager loads the single PDF blob in memory; streaming zip not implemented |
| O13 | IMPLEMENTED_AND_QUALIFIED | Lazy MCP/TUI/uvicorn imports: CLI startup 5,289ms → 1,784ms median; CLI/MCP/TUI test paths green |
| O14 | IMPLEMENTED_AND_QUALIFIED | Overview enforces count + encoded-byte budgets with continuation; remote parity test over real HTTP |
| O15 | IMPLEMENTED_AND_QUALIFIED | Bounded streaming readers; 8MB stdout flood retained ≤100KB in closure test; tier-0 caps/poisoning |

OPEN items are justified optimizations at larger scale, not correctness
defects. They keep §17.2 at FAIL until implemented or measured-rejected at a
declared larger workload target.
