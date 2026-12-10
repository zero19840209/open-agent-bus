from __future__ import annotations

import threading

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
