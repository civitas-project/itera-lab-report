"""Module entrypoint ``python -m laprak.services.worker``."""

from __future__ import annotations

from laprak.services.worker.runner import run_worker_cli

if __name__ == "__main__":
    raise SystemExit(run_worker_cli())
