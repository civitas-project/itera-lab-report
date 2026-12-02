# ADR-0005: CPython 3.14 Compatibility Adjustments (Polars Runtime & Keyring)

- **Status:** Accepted
- **Date:** 2026-12-02
- **Links:** IDDE 5.1, 5.11, 7.9, 8.7; AUD-03; I-32, I-62; AC-01, AC-09, AC-12

## Context

Preflight probing on the target host (`Intel Core i5-3320M CPU @ 2.60GHz`, Void Linux `6.18.62_1`, CPython `3.14.8`) revealed two platform behaviors:
1. Importing `polars` emitted a `RuntimeWarning` that CPU features `avx2, fma, bmi1, bmi2, lzcnt, movbe` are absent and recommended `polars[rtcompat]` to avoid crashes on non-AVX2 x86_64 processors.
2. `keyring.get_keyring()` returned `keyring.backends.fail.Keyring` in the headless session without an active SecretService/KWallet daemon.

## Decision

1. Specify `polars[rtcompat]` inside the optional `academic` extra in `pyproject.toml`, keeping `academic` optional and never imported by core.
2. Probe `keyring.get_keyring()` explicitly in `itera-lab-report doctor` and credential adapters; fail closed when `fail.Keyring` or `null.Keyring` is active rather than falling back to plaintext storage, while allowing explicit scoped non-persisted credentials (or `0600` protected token paths in explicitly configured headless profiles).

## Consequences

- Avoids illegal-instruction crashes on non-AVX2 x86_64 hardware while keeping core dependencies minimal.
- Upholds `LAPRAK_BLUEPRINT.md` §4.1 ("platform keyring availability must be verified; no insecure fallback").
