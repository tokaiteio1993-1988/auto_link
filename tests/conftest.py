"""Shared local HTTP server fixture for offline deterministic tests."""

from __future__ import annotations

import http.server
import socketserver
import threading
from typing import Dict, Tuple

import pytest


class _MockHandler(http.server.BaseHTTPRequestHandler):
    hits: Dict[Tuple[str, str], int] = {}
    lock = threading.Lock()

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass

    def _record(self, method: str, path: str) -> int:
        with self.lock:
            key = (method, path)
            self.hits[key] = self.hits.get(key, 0) + 1
            return self.hits[key]

    def do_HEAD(self) -> None:
        self._record("HEAD", self.path)
        if self.path in ("/ok", "/dup", "/blog/post.html", "/img.png", "/app.js"):
            self.send_response(200)
            self.end_headers()
        elif self.path == "/head-blocked":
            self.send_response(405)
            self.end_headers()
        elif self.path == "/rate-limited":
            self.send_response(429)
            self.send_header("Retry-After", "0")
            self.end_headers()
        elif self.path == "/flaky":
            self.send_response(503)
            self.send_header("Retry-After", "0")
            self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self) -> None:
        count = self._record("GET", self.path)
        if self.path in ("/ok", "/head-blocked", "/blog/post.html", "/img.png", "/app.js"):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
        elif self.path == "/rate-limited":
            self.send_response(429)
            self.send_header("Retry-After", "0")
            self.end_headers()
        elif self.path == "/flaky":
            if count == 1:
                self.send_response(503)
                self.send_header("Retry-After", "0")
                self.end_headers()
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"recovered")
        else:
            self.send_response(404)
            self.end_headers()


class _ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


class LocalServer:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url

    @property
    def hits(self) -> Dict[Tuple[str, str], int]:
        return _MockHandler.hits

    def reset_hits(self) -> None:
        with _MockHandler.lock:
            _MockHandler.hits.clear()


@pytest.fixture(autouse=True)
def _isolated_language(monkeypatch, tmp_path):
    """Run every test in English with a throwaway config dir (never touch the real user config)."""
    from auto_link import i18n

    monkeypatch.setenv(i18n.ENV_LANG, "en")
    monkeypatch.setenv(i18n.ENV_CONFIG_DIR, str(tmp_path / "auto_link_config"))
    i18n.set_language("en")
    yield
    i18n.set_language("en")


@pytest.fixture(scope="session")
def _http_server():
    server = _ThreadedHTTPServer(("127.0.0.1", 0), _MockHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield LocalServer(f"http://127.0.0.1:{port}")
    server.shutdown()


@pytest.fixture()
def local_server(_http_server: LocalServer) -> LocalServer:
    _http_server.reset_hits()
    return _http_server
