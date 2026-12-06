"""Managed Uvicorn server host enforcing fail-closed bind security for Authority."""

from __future__ import annotations

import contextlib
import socket
import ssl
import threading
import time
from typing import TYPE_CHECKING

import uvicorn

from itera_lab_report.adapters.transport.auth import validate_bind_security
from itera_lab_report.adapters.transport.authority_http import create_authority_fastapi_app

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from itera_lab_report.services.authority.app import AuthorityRuntime


class _ThreadedUvicornServer(uvicorn.Server):
    def install_signal_handlers(self) -> None:
        return None


class UvicornAuthorityServer:
    """Thread-hosted Uvicorn ASGI server for loopback IPC or TLS remote Authority."""

    def __init__(
        self,
        runtime: AuthorityRuntime,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        tls_certfile: Path | None = None,
        tls_keyfile: Path | None = None,
    ) -> None:
        validate_bind_security(host, tls_certfile=tls_certfile, tls_keyfile=tls_keyfile)
        self._runtime = runtime
        self._host = host
        self._port = port
        self._tls_certfile = tls_certfile
        self._tls_keyfile = tls_keyfile
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None
        self._bound_port: int | None = None

    @property
    def base_url(self) -> str:
        if self._bound_port is None:
            raise RuntimeError("Server is not started")
        scheme = "https" if self._tls_certfile is not None else "http"
        return f"{scheme}://{self._host}:{self._bound_port}"

    def start(self, *, startup_timeout: float = 5.0) -> str:
        """Bind socket, start Uvicorn loop in daemon thread, and wait until ready."""
        if self._server is not None:
            return self.base_url
        family = socket.AF_INET6 if ":" in self._host else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self._host, self._port))
        sock.listen(128)
        self._bound_port = int(sock.getsockname()[1])
        self._sock = sock

        app = create_authority_fastapi_app(self._runtime)
        config = uvicorn.Config(
            app=app,
            host=self._host,
            port=self._bound_port,
            log_level="warning",
            access_log=False,
            ssl_certfile=str(self._tls_certfile) if self._tls_certfile else None,
            ssl_keyfile=str(self._tls_keyfile) if self._tls_keyfile else None,
            ssl_version=ssl.PROTOCOL_TLS_SERVER,
        )
        server = _ThreadedUvicornServer(config)
        self._server = server

        thread = threading.Thread(
            target=server.run,
            kwargs={"sockets": [sock]},
            daemon=True,
            name="itera-lab-report-authority-uvicorn",
        )
        self._thread = thread
        thread.start()

        deadline = time.monotonic() + startup_timeout
        while not server.started:
            if time.monotonic() >= deadline or not thread.is_alive():
                self.stop()
                raise RuntimeError("Uvicorn authority server failed to become ready")
            time.sleep(0.02)
        return self.base_url

    def stop(self) -> None:
        """Signal graceful Uvicorn shutdown and close bound socket."""
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=5.0)
        if self._sock is not None:
            with contextlib.suppress(OSError):
                self._sock.close()
        self._server = None
        self._thread = None
        self._sock = None


@contextlib.contextmanager
def run_authority_server(
    runtime: AuthorityRuntime,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    tls_certfile: Path | None = None,
    tls_keyfile: Path | None = None,
) -> Generator[UvicornAuthorityServer]:
    """Context manager guaranteeing clean startup and teardown of Authority HTTP server."""
    srv = UvicornAuthorityServer(
        runtime,
        host=host,
        port=port,
        tls_certfile=tls_certfile,
        tls_keyfile=tls_keyfile,
    )
    srv.start()
    try:
        yield srv
    finally:
        srv.stop()
