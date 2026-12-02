# Conformance Matrix

Updated: 2026-12-02 (M7 RC verification)

## Platform & Distribution Matrix (CPython 3.14.x)

| Profile | OS / Arch | Python Patch | Distribution Channel | Tier-2 Isolation | Status | Evidence / Blocker |
|---|---|---|---|---|---|---|
| `linux-x86_64` | Void Linux `6.18.62_1` `x86_64` | `3.14.8` | Source / Wheel / sdist (`uv_build`) | `bubblewrap 0.13.1` (`--unshare-all --cap-drop ALL --clearenv`) | `VERIFIED` (RC only; external blockers open) | Clean-venv wheel & sdist smoke (`version`, `doctor`, `plugin list`, `init`, `produce`), `pytest`, `pip-audit`, SBOM |
| `linux-x86_64-standalone` | Void Linux `6.18.62_1` `x86_64` | `3.14.8` | PyInstaller `6.22.3` `--onefile` ELF | `bubblewrap 0.13.1` | `VERIFIED` (RC smoke) | `laprak` 73 MiB standalone ELF passed `version`, `doctor`, `init`, `produce` (3-page verified PDF + ZIP) |
| `linux-aarch64` | Linux `aarch64` | `3.14.x` | Wheel / sdist / PyInstaller | `bubblewrap` (untested) | `BLOCKED` | `BLK-PLATFORM-MATRIX` (no runner) |
| `macos-x86_64` | macOS `x86_64` | `3.14.x` | Wheel / sdist / PyInstaller | Seatbelt (unimplemented/unverified) | `BLOCKED` | `BLK-PLATFORM-MATRIX` (no runner) |
| `macos-arm64` | macOS `arm64` | `3.14.x` | Wheel / sdist / PyInstaller | Seatbelt (unimplemented/unverified) | `BLOCKED` | `BLK-PLATFORM-MATRIX` (no runner) |
| `windows-x86_64` | Windows `x86_64` | `3.14.x` | Wheel / sdist / PyInstaller | Job Object + AppContainer (unimplemented/unverified) | `BLOCKED` | `BLK-PLATFORM-MATRIX` (no runner) |

## Optional Dependency Extras Matrix

| Extra | Packages | Host Verified (`linux-x86_64`, Py 3.14.8) | Notes |
|---|---|---|---|
| Base (core + interfaces + services) | `defusedxml`, `pydantic`, `typer`, `textual`, `rich`, `mcp`, `fastapi`, `uvicorn`, `httpx`, `structlog`, `opentelemetry-*`, `platformdirs`, `keyring`, `pdfplumber`, `pypdfium2`, `pillow`, `networkx`, `tomli-w` | `VERIFIED` | `defusedxml>=0.7.1` added after clean wheel smoke caught transitive-only omission; wheel & sdist pass clean install |
| `agent` | `pydantic-ai-slim` | Dry-run resolved (`2.77.0`) | Optional; external MCP/CLI/SDK run cleanly without it |
| `ocr` | `pytesseract` | Dry-run resolved (`0.3.13`); native `tesseract` missing | `BLK-OCR-TESSERACT` |
| `vision` | `opencv-python-headless` | Dry-run resolved (`5.1.0.95`) | Optional image checks |
| `academic` | `numpy`, `scipy`, `sympy`, `polars[rtcompat]`, `matplotlib`, `pybtex` | Dry-run resolved together with `[agent,ocr,vision]` (88 pkgs) | `polars` uses `[rtcompat]` on i5-3320M (no AVX2/FMA); see `ADR-0005` |
