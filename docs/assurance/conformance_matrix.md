# Platform and Extras Compatibility Matrix

Updated: 2026-12-02

## Platform and Distribution Matrix (CPython 3.14.x)

| Profile | OS / Arch | Python Target | Distribution Channel | Tier-2 Isolation | Status | Verification Scope |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `linux-x86_64` | Linux `x86_64` | `3.14` | Source / Wheel / sdist (`uv_build`) | `bubblewrap` (`--unshare-all --cap-drop ALL --clearenv`) | `VERIFIED` (external blockers documented) | Clean-venv wheel & sdist smoke (`version`, `doctor`, `plugin list`, `init`, `produce`), `pytest`, `pip-audit`, SBOM |
| `linux-x86_64-standalone` | Linux `x86_64` | `3.14` | PyInstaller `--onefile` ELF | `bubblewrap` | `VERIFIED` (host smoke) | Standalone binary verified across `version`, `doctor`, `init`, `produce` |
| `linux-aarch64` | Linux `aarch64` | `3.14` | Wheel / sdist / PyInstaller | `bubblewrap` (untested) | `BLOCKED` | `BLK-PLATFORM-MATRIX` (no native runner) |
| `macos-x86_64` | macOS `x86_64` | `3.14` | Wheel / sdist / PyInstaller | Seatbelt (unimplemented) | `BLOCKED` | `BLK-PLATFORM-MATRIX` (no native runner) |
| `macos-arm64` | macOS `arm64` | `3.14` | Wheel / sdist / PyInstaller | Seatbelt (unimplemented) | `BLOCKED` | `BLK-PLATFORM-MATRIX` (no native runner) |
| `windows-x86_64` | Windows `x86_64` | `3.14` | Wheel / sdist / PyInstaller | Job Object + AppContainer (unimplemented) | `BLOCKED` | `BLK-PLATFORM-MATRIX` (no native runner) |

## Optional Dependency Extras

| Extra | Packages | Verification Status (`linux-x86_64`, CPython 3.14) | Notes |
| :--- | :--- | :--- | :--- |
| Base | `defusedxml`, `pydantic`, `typer`, `textual`, `rich`, `mcp`, `fastapi`, `uvicorn`, `httpx`, `structlog`, `opentelemetry-*`, `platformdirs`, `keyring`, `pdfplumber`, `pypdfium2`, `pillow`, `networkx`, `tomli-w` | `VERIFIED` | `defusedxml>=0.7.1` included explicitly for offline SVG/XML sanitization |
| `agent` | `pydantic-ai-slim` | Dependency resolution verified (`2.77.0`) | Optional; CLI, TUI, MCP, and SDK operate without it |
| `ocr` | `pytesseract` | Dependency resolution verified (`0.3.13`); host `tesseract` required at runtime | Fails cleanly with explicit blocker when `tesseract` is missing |
| `vision` | `opencv-python-headless` | Dependency resolution verified (`5.1.0`) | Optional visual inspection support |
| `academic` | `numpy`, `scipy`, `sympy`, `polars[rtcompat]`, `matplotlib`, `pybtex` | Dry-run resolved together with `[agent,ocr,vision]` (88 packages) | Uses `polars[rtcompat]` for non-AVX2 `x86_64` CPUs ([ADR-0005](../adr/ADR-0005-python314-polars-rtcompat-and-headless-keyring.md)) |
