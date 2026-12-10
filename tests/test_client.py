from __future__ import annotations

import socket
import threading
from http.client import HTTPMessage
from urllib.error import HTTPError

import pytest

from open_agent_bus import client
from open_agent_bus.service import create_server


def test_environment_proxy_is_not_used_for_loopback(tmp_path, monkeypatch):
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("no_proxy", "")
    monkeypatch.setenv("NO_PROXY", "")

    server = create_server(tmp_path / "data", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        result = client.request_json(base_url, "GET", "/status")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert result["ok"] is True


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1:8765", "http://localhost:1", "http://[::1]:9"],
)
def test_resolve_service_url_accepts_loopback(url):
    assert client.resolve_service_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com:8765",
        "http://192.168.0.10:8765",
        "http://0.0.0.0:8765",
        "http://127.0.0.1.evil.example:8765",
    ],
)
def test_resolve_service_url_rejects_remote(url):
    with pytest.raises(ValueError):
        client.resolve_service_url(url)


def test_public_client_api_rejects_remote_url_before_opening(monkeypatch):
    opened = []

    class RecordingOpener:
        def open(self, *args, **kwargs):
            opened.append((args, kwargs))
            raise AssertionError("opener must not be called for a remote destination")

    monkeypatch.setattr(client, "_OPENER", RecordingOpener())

    with pytest.raises(ValueError):
        client.send_message(
            "http://example.com:8765",
            sender="alice",
            recipient="bob",
            message="remote",
            message_id="msg_remote",
        )
    with pytest.raises(ValueError):
        client.request_json("http://example.com:8765", "GET", "/status")
    with pytest.raises(ValueError):
        client.pending_messages("http://192.168.0.10:8765", agent="bob", peek=True)

    assert opened == []


class _FailingReader:
    def __init__(self, exc: BaseException):
        self.exc = exc

    def read(self, *args, **kwargs):
        raise self.exc

    def close(self) -> None:
        pass


class _RaisingOpener:
    def __init__(self, exc: BaseException):
        self.exc = exc

    def open(self, *args, **kwargs):
        raise self.exc


def _http_error_with_failing_body(exc: BaseException) -> HTTPError:
    return HTTPError(
        "http://127.0.0.1:8765/messages",
        503,
        "Service Unavailable",
        HTTPMessage(),
        _FailingReader(exc),
    )


@pytest.mark.parametrize(
    "read_exc",
    [TimeoutError("timed out"), ConnectionResetError("reset by peer")],
)
def test_http_error_body_read_failure_is_structured(monkeypatch, read_exc):
    monkeypatch.setattr(
        client, "_OPENER", _RaisingOpener(_http_error_with_failing_body(read_exc))
    )

    with pytest.raises(client.ServiceError) as excinfo:
        client.send_message(
            "http://127.0.0.1:8765",
            sender="alice",
            recipient="bob",
            message="maybe delivered",
            message_id="msg_error",
        )

    assert not isinstance(excinfo.value, client.ServiceUnavailable)
    assert excinfo.value.status == 503


def test_redirect_is_not_followed():
    first = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    first.bind(("127.0.0.1", 0))
    first.listen(1)
    port = first.getsockname()[1]

    second = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    second.bind(("127.0.0.1", 0))
    second.listen(1)
    second.settimeout(0.5)
    second_port = second.getsockname()[1]

    def serve_redirect() -> None:
        try:
            connection, _address = first.accept()
            connection.recv(65536)
            connection.sendall(
                (
                    "HTTP/1.1 302 Found\r\n"
                    f"Location: http://127.0.0.1:{second_port}/status\r\n"
                    "Content-Length: 0\r\n"
                    "\r\n"
                ).encode("ascii")
            )
            connection.close()
        finally:
            first.close()

    thread = threading.Thread(target=serve_redirect, daemon=True)
    thread.start()
    try:
        with pytest.raises(client.ServiceError) as excinfo:
            client.request_json(f"http://127.0.0.1:{port}", "GET", "/status")
    finally:
        thread.join(timeout=5)

    followed = []
    try:
        connection, _address = second.accept()
        followed.append(True)
        connection.close()
    except socket.timeout:
        pass
    finally:
        second.close()

    assert not isinstance(excinfo.value, client.ServiceUnavailable)
    assert excinfo.value.status == 302
    assert followed == []
