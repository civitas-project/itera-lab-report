Operations & Runbooks
=====================

1. Local Preflight & Host Verification
--------------------------------------

Run preflight diagnostics before initializing workspaces or executing sandboxed course plugins:

.. code-block:: bash

   uv sync --locked --all-groups
   uv run --locked itera-lab-report version --json
   uv run --locked itera-lab-report doctor --json

2. Authority Initialization & Lifecycle
---------------------------------------

Initialize a workspace, register courses with explicit academic policies, and inspect state:

.. code-block:: bash

   uv run --locked itera-lab-report init --workspace-id ws_main --json
   uv run --locked itera-lab-report service status --json

Non-loopback HTTP/MCP binds fail closed unless explicit TLS certificate and key paths are configured:

.. code-block:: bash

   uv run --locked itera-lab-report service start --host 0.0.0.0 --tls-cert cert.pem --tls-key key.pem

3. Recovery, Lease Sweeps & CAS Garbage Collection
--------------------------------------------------

To rebuild relational projections from the append-only SQLite event log and sweep stale staging pins:

.. code-block:: bash

   uv run --locked itera-lab-report service recover --json
   uv run --locked itera-lab-report service recover --apply-gc --json

4. Consistent Backup & Erasure-Safe Restore
-------------------------------------------

Create an online SQLite + CAS snapshot excluding already-erased protected references:

.. code-block:: bash

   uv run --locked itera-lab-report service backup ./backups/snap_01 --json

Restore verifies every digest in ``backup_manifest.json`` and preserves active
``erasure_barriers`` so restoring an older snapshot cannot resurrect previously erased PII:

.. code-block:: bash

   uv run --locked itera-lab-report service restore ./backups/snap_01 --json

5. Operator TUI Console & Stale Conflict Recovery
-------------------------------------------------

Launch the keyboard-accessible Textual console for Decision Inbox triage:

.. code-block:: bash

   uv run --locked itera-lab-report tui --report-id rep1

- Keys ``1`` / ``2`` / ``3`` switch between Tasks, Decision Inbox, and Gaps; ``t`` switches dark and light modes.
- Select a pending row with arrow keys and press ``a`` (primary option) or ``d`` (secondary/reject option) to resolve it cleanly.
- If a background worker mutates revisions after snapshot load, ``[STALE WATERMARK]`` appears and
  stale approval returns ``REVISION_CONFLICT``; press ``r`` to reload.
- Run ``uv run --locked itera-lab-report mcp stdio`` to expose authoritative MCP tools to external clients.
