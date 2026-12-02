"""Module entrypoint ``python -m itera_lab_report.services.worker``."""

from __future__ import annotations

from itera_lab_report.services.worker.runner import run_worker_cli

if __name__ == "__main__":
    raise SystemExit(run_worker_cli())
