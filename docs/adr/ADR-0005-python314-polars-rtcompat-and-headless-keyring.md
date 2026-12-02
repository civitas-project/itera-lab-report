# ADR-0005: CPython 3.14 Compatibility (Polars Runtime and Headless Keyring)

Status: Accepted  
Date: 2026-12-02

## Context

Host probing on non-AVX2 Linux `x86_64` workstations running CPython `3.14` revealed two runtime behaviors:
1. Importing standard `polars` emitted a `RuntimeWarning` when CPU features `avx2, fma, bmi1, bmi2, lzcnt, movbe` are absent and recommended `polars[rtcompat]` to prevent crashes on older `x86_64` processors.
2. `keyring.get_keyring()` resolved to `keyring.backends.fail.Keyring` in headless Linux sessions lacking an active SecretService or KWallet daemon.

## Decision

1. Specify `polars[rtcompat]` inside the optional `academic` extra in `pyproject.toml`, keeping `academic` optional and never imported by the core package.
2. Probe `keyring.get_keyring()` explicitly in `itera-lab-report doctor` and credential adapters; fail closed when `fail.Keyring` or `null.Keyring` is active rather than falling back to plaintext storage, while allowing explicit scoped non-persisted credentials in explicitly configured headless profiles.

## Consequences

- Prevents illegal-instruction crashes on non-AVX2 `x86_64` hardware while keeping core dependencies minimal.
- Preserves the fail-closed credential policy with no silent insecure fallback.
