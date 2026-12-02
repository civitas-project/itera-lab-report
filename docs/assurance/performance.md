# Performance Baseline & Budgets

**Status:** `MEASURED_LOCAL_HOST` (Verified in M6 via `pytest-benchmark` on `2026-12-02` against `linux-x86_64`).

## Host Measurement Profile

- **CPU:** `Intel(R) Core(TM) i5-3320M CPU @ 2.60GHz` (no AVX2/FMA; dual-core 4-thread Ivy Bridge)
- **OS:** Void Linux `6.18.62_1` (`x86_64`)
- **Runtime:** CPython `3.14.8`, SQLite `3.53.4`, Typst `0.15.1`, bubblewrap `0.13.1`
- **Command:** `uv run --locked pytest tests/benchmark/test_m6_performance.py -v --benchmark-json=/tmp/itera_lab_report_m6_bench.json`

## Measured Results & Budgets

All timings below are verbatim measured outputs from `tests/benchmark/test_m6_performance.py` (`synthetic test-only` fixtures). Target budgets add realistic headroom for this dual-core hardware profile while enforcing strict regression ceilings.

| Workload | Rounds | Min (ms) | Median (ms) | Mean (ms) | Max (ms) | Local Hardware Budget (ms) | Status |
|---|---:|---:|---:|---:|---:|---:|---|
| Selective DAG invalidation (`revise`) | 5 | 3.6427 | 6.9889 | 6.5898 | 7.8949 | <= 25.0 | `PASS` |
| Worker interruption & reconciliation (`resume`) | 3 | 44.1696 | 60.1740 | 57.7615 | 68.9409 | <= 200.0 | `PASS` |
| Parallel isolated plugins (`CN` + `DB bwrap`) | 3 | 73.2311 | 85.9617 | 85.3149 | 96.7518 | <= 350.0 | `PASS` |
| Page-linked PDF ingestion (`ingest`) | 5 | 343.9074 | 451.3659 | 425.2943 | 454.0908 | <= 1,500.0 | `PASS` |
| Offline hermetic Typst rebuild (`rebuild`) | 3 | 727.8841 | 740.3961 | 737.6262 | 744.5985 | <= 2,000.0 | `PASS` |
| Full render + SVG/PDF verify + ZIP (`produce`) | 3 | 965.5554 | 1,176.2489 | 1,153.7692 | 1,319.5033 | <= 3,500.0 | `PASS` |

## Caveats & Scope Boundaries

- Live institutional module PDFs (`BLK-SOURCE-CN`, `BLK-SOURCE-DB`, `BLK-SOURCE-OOP`) and Tesseract OCR (`BLK-OCR-TESSERACT`) remain outside this measured fixture baseline and require re-benchmarking once unblocked.
