# Performance Benchmarks and Budgets

Reference benchmark suite covering selective DAG invalidation, crash reconciliation, sandboxed course plugins, PDF ingestion, offline Typst builds, and end-to-end packaging.

## Reference Profile and Command

Reference measurements were collected on a non-AVX2 `linux-x86_64` host running CPython `3.14.8`, SQLite `3.53.4`, Typst `0.15.1`, and `bubblewrap` `0.13.1` using synthetic test-only fixtures.

Reproduce benchmarks on any local Linux `x86_64` host:

```bash
uv run --locked pytest tests/benchmark/test_m6_performance.py -v --benchmark-only
```

## Measured Reference Timings and Budgets

| Workload | Rounds | Min (ms) | Median (ms) | Mean (ms) | Max (ms) | Reference Budget (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Selective DAG invalidation (`revise`) | 5 | 3.6427 | 6.9889 | 6.5898 | 7.8949 | <= 25.0 |
| Worker crash reconciliation (`resume`) | 3 | 44.1696 | 60.1740 | 57.7615 | 68.9409 | <= 200.0 |
| Parallel isolated plugins (`CN` + `DB bwrap`) | 3 | 73.2311 | 85.9617 | 85.3149 | 96.7518 | <= 350.0 |
| Page-linked PDF ingestion (`ingest`) | 5 | 343.9074 | 451.3659 | 425.2943 | 454.0908 | <= 1,500.0 |
| Offline Typst rebuild (`rebuild`) | 3 | 727.8841 | 740.3961 | 737.6262 | 744.5985 | <= 2,000.0 |
| End-to-end render, verify, and ZIP (`produce`) | 3 | 965.5554 | 1,176.2489 | 1,153.7692 | 1,319.5033 | <= 3,500.0 |

## Scope Caveats

Live institutional module PDFs (`BLK-SOURCE-*`) and native Tesseract OCR execution (`BLK-OCR-TESSERACT`) sit outside this fixture baseline and should be measured locally when supplied.
