# Contributing Guide & Local Verification Gates

This guide documents development environment setup, boundary rules, Typst template invariants, and required verification gates for `itera-lab-report`.

---

## 1. Development Environment Setup

Development requires CPython `>=3.14,<3.15` (tested on `3.14.8`), `uv` (`>=0.13.9`), `typst` (`>=0.15.0`), and Linux `bubblewrap` (`bwrap`) with `prlimit` for isolated plugin execution, plus optional `javac`/`java` (OpenJDK `>=17`), `pdftotext`, and `tesseract`.

Install locked dependencies and verify host diagnostics:

```bash
uv sync --locked --all-groups
uv run --locked itera-lab-report version --json
uv run --locked itera-lab-report doctor --json
```

---

## 2. Branch & Commit Conventions

- `main` holds verified releasable commits (`Initial release`). Create short-lived work branches off `main` using `feat/<topic>`, `fix/<topic>`, `perf/<topic>`, or `docs/<topic>`.
- Write imperative Conventional Commits naming affected components and linked ADR or acceptance identifiers (no emojis or em-dashes):
  ```text
  fix(templates): enforce proportional inline monospace scaling in b5.typ
  ```

---

<!-- @gov:CONTRIB-VERIFY -->
## 3. Local Quality Gates

Every change must exit `0` across all configured checks before pushing:

```bash
# 1. Dependency lock & environment sync
uv lock --check
uv sync --locked --all-groups

# 2. Linting, formatting, and strict static typing
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked basedpyright

# 3. Hexagonal dependency boundary verification
uv run --locked lint-imports

# 4. Full stratified test suite (unit, property, contract, integration, fault, conformance, e2e, benchmark)
uv run --locked pytest

# 5. Documentation & vulnerability / governance checks
uv run --locked sphinx-build -W -n -b html docs docs/_build
uv run --locked pip-audit
asep check

# 6. Wheel and sdist packaging check
uv build
```

---

## 4. Architecture & Typography Invariants

- Keep `src/itera_lab_report/domain/` free of external imports (`test_domain_has_no_forbidden_imports`). Never import concrete adapters or `sqlite3` inside `interfaces/`, `application/`, `governance/`, `ports/`, or `contracts/`.
- All external Pydantic models inherit from `StrictModel` (`extra="forbid", strict=True`) with explicit `schema_version` fields; incompatible major versions must fail closed and minor schema migrations must add tested upcasters in `src/itera_lab_report/domain/upcasters.py`.
- Keep B5 (`b5.typ`) geometry (`176mm x 250mm`, `25.4mm` margins, `leading: 0.75em`, `spacing: 0.75em`, banner `top-edge: "bounds", bottom-edge: "bounds"`, `0.90em` inline monospace, centered `18pt` Garamond H1, and `show table: set par(justify: false, leading: 0.55em)`) and `PdfSvgDocumentVerifier` checks (`<= 0.5pt` cover anchors, zero placeholder strings, zero body margin overflow) intact across changes.
- Never commit proprietary third-party font files, personal `profile.toml`, student NIMs, screenshots, or `.sqlite`/`.db` state into git or ZIP test fixtures.

---

## 5. Submitting Changes

1. Verify every changed Python module passes `basedpyright` with 0 errors and docstring contracts pass `asep check`.
2. Update or add tests covering both normal and failure paths.
3. Re-render modified `.puml` diagrams into `docs/diagrams/rendered/*.svg` via `asep render`.
4. Confirm clean `git status` before pushing (never stage `.hypothesis`, `.pytest_cache`, `docs/_build`, `dist`, or scratch SVGs).
