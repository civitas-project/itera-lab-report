"""Closure C4/B18: real TLS handshake + bearer auth for MCP HTTP (no mocks)."""

from __future__ import annotations

import http.client
import shutil
import socket
import ssl
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from itera_lab_report.interfaces.sdk import IteraLabReportClient


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.mark.conformance
@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl binary unavailable")
def test_mcp_http_real_tls_and_bearer_auth(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    client = IteraLabReportClient.from_data_dir(data_dir, actor_ref="human_1")
    assert client.create_workspace(workspace_id="ws1").status.value == "accepted"

    cert = tmp_path / "cert.pem"
    key = tmp_path / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-keyout",
            str(key),
            "-out",
            str(cert),
            "-days",
            "1",
            "-nodes",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
        ],
        capture_output=True,
        check=True,
        timeout=60,
    )
    port = _free_port()
    script = tmp_path / "serve.py"
    script.write_text(
        "import sys\n"
        "from pathlib import Path\n"
        "from itera_lab_report.interfaces.sdk import IteraLabReportClient\n"
        "from itera_lab_report.interfaces.mcp import serve_mcp_http\n"
        "client = IteraLabReportClient.from_data_dir(Path(sys.argv[1]), actor_ref='human_1')\n"
        "serve_mcp_http(client, host='127.0.0.1', port=int(sys.argv[2]), "
        "tls_certfile=Path(sys.argv[3]), tls_keyfile=Path(sys.argv[4]), "
        "bearer_token='secret-token')\n",
        encoding="utf-8",
    )
    proc = subprocess.Popen(
        [sys.executable, str(script), str(data_dir), str(port), str(cert), str(key)],
        cwd=str(Path(__file__).resolve().parents[2]),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        # Wait for the TLS listener.
        deadline = time.time() + 30
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        while True:
            try:
                raw = socket.create_connection(("127.0.0.1", port), timeout=2)
                with raw, ctx.wrap_socket(raw, server_hostname="127.0.0.1") as tls:
                    assert tls.version() is not None
                break
            except OSError:
                if proc.poll() is not None:
                    out = proc.stdout.read() if proc.stdout else ""
                    raise AssertionError(f"server exited early: {out}") from None
                assert time.time() < deadline, "TLS listener did not start"
                time.sleep(0.2)

        # Plaintext HTTP on the TLS port must fail the handshake.
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/mcp")
        with pytest.raises((ssl.SSLError, http.client.HTTPException, OSError)):
            conn.getresponse()

        # Wrong bearer token over real TLS -> 401 from auth middleware.
        body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "closure-test", "version": "1.0.0"},
            },
        }
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        with httpx.Client(verify=ctx, timeout=10) as https:
            wrong = https.post(
                f"https://127.0.0.1:{port}/mcp",
                json=body,
                headers={**headers, "Authorization": "Bearer wrong-token"},
            )
            assert wrong.status_code == 401, wrong.status_code
            ok = https.post(
                f"https://127.0.0.1:{port}/mcp",
                json=body,
                headers={**headers, "Authorization": "Bearer secret-token"},
            )
            assert ok.status_code != 401, ok.status_code
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
