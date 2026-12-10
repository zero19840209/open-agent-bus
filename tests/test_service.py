from __future__ import annotations

import json
import threading
from http.client import HTTPConnection
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from open_agent_bus.service import create_server


@pytest.fixture()
def service(tmp_path):
    server = create_server(tmp_path / "data", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield base_url, tmp_path / "data"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def call(
    base_url: str,
    method: str,
    path: str,
    *,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    body = None
    request_headers = {"Accept": "application/json"}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    if headers:
        request_headers.update(headers)
    request = Request(base_url + path, data=body, headers=request_headers, method=method)
    try:
        with urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_status_and_send_pending_ack_history(service):
    base_url, _data_dir = service

    with urlopen(base_url + "/status", timeout=5) as response:
        assert response.headers.get("Access-Control-Allow-Origin") is None

    status, payload = call(base_url, "GET", "/status")
    assert status == 200
    assert payload["ok"] is True
    assert payload["protocol"] == 1
    assert payload["counts"] == {"messages": 0, "pending": 0}

    status, payload = call(
        base_url,
        "POST",
        "/messages",
        payload={"sender": "alice", "recipient": "bob", "message": "hello"},
    )
    assert status == 201
    assert payload["created"] is True
    message_id = payload["message"]["message_id"]
    assert payload["message"]["delivered"] is False

    status, payload = call(base_url, "GET", "/messages/pending?agent=bob&peek=1")
    assert status == 200
    assert payload["peek"] is True
    assert payload["count"] == 1
    assert payload["messages"][0]["delivered"] is False

    status, payload = call(base_url, "GET", "/messages/pending?agent=bob")
    assert status == 200
    assert payload["peek"] is True
    assert payload["messages"][0]["delivered"] is False

    status, payload = call(
        base_url,
        "POST",
        "/messages/pending",
        payload={"agent": "bob"},
    )
    assert status == 200
    assert payload["peek"] is False
    assert payload["messages"][0]["delivered"] is True

    status, payload = call(
        base_url,
        "POST",
        f"/messages/{message_id}/ack",
        payload={"agent": "bob"},
    )
    assert status == 200
    assert payload["acknowledged"] is True
    assert payload["already_acknowledged"] is False

    status, payload = call(base_url, "GET", "/messages/pending?agent=bob")
    assert payload["count"] == 0

    status, payload = call(
        base_url,
        "POST",
        f"/messages/{message_id}/ack",
        payload={"agent": "bob"},
    )
    assert status == 200
    assert payload["already_acknowledged"] is True

    status, payload = call(base_url, "GET", "/messages/history")
    assert status == 200
    assert payload["count"] == 1
    assert payload["messages"][0]["acknowledged"] is True


def test_send_is_idempotent_by_message_id(service):
    base_url, _data_dir = service
    payload = {
        "sender": "alice",
        "recipient": "bob",
        "message": "hello",
        "message_id": "msg_fixed",
    }

    first_status, first = call(base_url, "POST", "/messages", payload=payload)
    second_status, second = call(base_url, "POST", "/messages", payload=payload)

    assert first_status == 201
    assert first["created"] is True
    assert second_status == 200
    assert second["created"] is False
    assert second["message"]["message_id"] == "msg_fixed"

    conflict_status, conflict = call(
        base_url,
        "POST",
        "/messages",
        payload={**payload, "message": "different"},
    )
    assert conflict_status == 409
    assert conflict["error"]["code"] == "conflict"

    status, history = call(base_url, "GET", "/messages/history")
    assert status == 200
    assert history["count"] == 1


def test_history_limit_returns_most_recent_messages(service):
    base_url, _data_dir = service
    for index in range(3):
        call(
            base_url,
            "POST",
            "/messages",
            payload={"sender": "alice", "recipient": "bob", "message": f"m{index}"},
        )

    status, payload = call(base_url, "GET", "/messages/history?limit=2")
    assert status == 200
    assert payload["count"] == 2
    assert [item["message"] for item in payload["messages"]] == ["m1", "m2"]

    status, payload = call(base_url, "GET", "/messages/history?limit=0")
    assert status == 400


def test_ack_ownership_and_unknown_message(service):
    base_url, _data_dir = service
    _status, sent = call(
        base_url,
        "POST",
        "/messages",
        payload={"sender": "alice", "recipient": "bob", "message": "private"},
    )
    message_id = sent["message"]["message_id"]

    status, payload = call(
        base_url,
        "POST",
        f"/messages/{message_id}/ack",
        payload={"agent": "charlie"},
    )
    assert status == 403
    assert payload["error"]["code"] == "forbidden"

    status, payload = call(
        base_url,
        "POST",
        "/messages/msg_missing/ack",
        payload={"agent": "bob"},
    )
    assert status == 404


def test_browser_and_hostile_requests_are_rejected(service):
    base_url, _data_dir = service

    status, payload = call(
        base_url,
        "GET",
        "/status",
        headers={"Origin": "https://evil.example"},
    )
    assert status == 403
    assert payload["error"]["code"] == "forbidden"

    port = int(base_url.rsplit(":", 1)[1])
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", "/status", headers={"Host": "evil.example"})
        response = connection.getresponse()
        body = json.loads(response.read().decode("utf-8"))
    finally:
        connection.close()
    assert response.status == 403
    assert body["error"]["code"] == "forbidden"

    status, payload = call(base_url, "OPTIONS", "/messages")
    assert status == 405
    assert payload["error"]["code"] == "method_not_allowed"

    request = Request(
        base_url + "/messages",
        data=b'{"sender":"a","recipient":"b","message":"x"}',
        headers={"Content-Type": "text/plain"},
        method="POST",
    )
    with pytest.raises(HTTPError) as excinfo:
        urlopen(request, timeout=5)
    assert excinfo.value.code == 415
    assert b"unsupported_media_type" in excinfo.value.read()


def test_non_loopback_bind_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        create_server(tmp_path / "data", host="0.0.0.0", port=0)


def test_payload_limit(service):
    base_url, _data_dir = service
    request = Request(
        base_url + "/messages",
        data=b"x" * (1024 * 1024 + 1),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(HTTPError) as excinfo:
        urlopen(request, timeout=5)
    assert excinfo.value.code == 413


def test_concurrent_sends_are_not_lost(service):
    base_url, data_dir = service
    results: list[int] = []
    lock = threading.Lock()

    def send(index: int) -> None:
        status, _payload = call(
            base_url,
            "POST",
            "/messages",
            payload={"sender": "alice", "recipient": "bob", "message": f"m{index}"},
        )
        with lock:
            results.append(status)

    threads = [threading.Thread(target=send, args=(index,)) for index in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results == [201] * 10
    _status, history = call(base_url, "GET", "/messages/history")
    assert history["count"] == 10
    assert (data_dir / "history.jsonl").exists()


def test_error_response_closes_connection_and_discards_body(service):
    base_url, _data_dir = service
    port = int(base_url.rsplit(":", 1)[1])

    inner_body = json.dumps(
        {"sender": "mallory", "recipient": "bob", "message": "smuggled"}
    ).encode("utf-8")
    smuggled = (
        f"POST /messages HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        f"Content-Type: application/json\r\n"
        f"Content-Length: {len(inner_body)}\r\n"
        f"\r\n"
    ).encode("ascii") + inner_body

    import socket

    connection = socket.create_connection(("127.0.0.1", port), timeout=5)
    try:
        connection.sendall(
            (
                f"POST /messages HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                f"Origin: https://evil.example\r\n"
                f"Content-Type: text/plain\r\n"
                f"Content-Length: {len(smuggled)}\r\n"
                f"\r\n"
            ).encode("ascii") + smuggled
        )
        raw = b""
        while True:
            chunk = connection.recv(65536)
            if not chunk:
                break
            raw += chunk
    finally:
        connection.close()

    assert raw.startswith(b"HTTP/1.1 403")
    assert b"Connection: close" in raw
    assert b"forbidden" in raw

    _status, history = call(base_url, "GET", "/messages/history")
    assert history["count"] == 0


def test_unsupported_media_type_closes_connection_and_discards_body(service):
    base_url, _data_dir = service
    port = int(base_url.rsplit(":", 1)[1])

    inner_body = json.dumps(
        {"sender": "mallory", "recipient": "bob", "message": "smuggled"}
    ).encode("utf-8")
    smuggled = (
        f"POST /messages HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        f"Content-Type: application/json\r\n"
        f"Content-Length: {len(inner_body)}\r\n"
        f"\r\n"
    ).encode("ascii") + inner_body

    import socket

    connection = socket.create_connection(("127.0.0.1", port), timeout=5)
    try:
        connection.sendall(
            (
                f"POST /messages HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                f"Content-Type: text/plain\r\n"
                f"Content-Length: {len(smuggled)}\r\n"
                f"\r\n"
            ).encode("ascii") + smuggled
        )
        raw = b""
        while True:
            chunk = connection.recv(65536)
            if not chunk:
                break
            raw += chunk
    finally:
        connection.close()

    assert raw.startswith(b"HTTP/1.1 415")
    assert b"Connection: close" in raw

    _status, history = call(base_url, "GET", "/messages/history")
    assert history["count"] == 0


def test_message_with_unicode_line_separators_stays_readable(service):
    base_url, _data_dir = service
    text = "one\u2028two\u2029three\u0085four"

    status, payload = call(
        base_url,
        "POST",
        "/messages",
        payload={"sender": "alice", "recipient": "bob", "message": text},
    )
    assert status == 201

    status, status_payload = call(base_url, "GET", "/status")
    assert status == 200
    assert status_payload["counts"] == {"messages": 1, "pending": 1}

    status, payload = call(base_url, "GET", "/messages/history")
    assert status == 200
    assert payload["messages"][0]["message"] == text


def test_second_service_cannot_bind_the_same_port(tmp_path):
    first = create_server(tmp_path / "a", port=0)
    port = first.server_address[1]
    try:
        with pytest.raises(OSError):
            duplicate = create_server(tmp_path / "b", port=port)
            duplicate.server_close()
    finally:
        first.server_close()


def test_head_returns_json_method_not_allowed(service):
    base_url, _data_dir = service
    port = int(base_url.rsplit(":", 1)[1])
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("HEAD", "/status")
        response = connection.getresponse()
        body = response.read()
        content_type = response.getheader("Content-Type")
    finally:
        connection.close()
    assert response.status == 405
    assert content_type and content_type.startswith("application/json")
    assert body == b""


def test_whitespace_only_message_is_rejected_like_offline(service):
    base_url, _data_dir = service

    status, payload = call(
        base_url,
        "POST",
        "/messages",
        payload={"sender": "alice", "recipient": "bob", "message": "   "},
    )
    assert status == 400
    assert payload["error"]["code"] == "bad_request"

    status, payload = call(
        base_url,
        "POST",
        "/messages",
        payload={"sender": "alice", "recipient": "bob", "message": " hi "},
    )
    assert status == 201
    assert payload["message"]["message"] == " hi "


def test_peek_preserves_torn_tail_bytes(service):
    base_url, data_dir = service
    call(
        base_url,
        "POST",
        "/messages",
        payload={"sender": "alice", "recipient": "bob", "message": "complete"},
    )
    history_path = data_dir / "history.jsonl"
    history_path.write_bytes(
        history_path.read_bytes() + b'{"message_id": "msg_torn", "sender": "\xe4\xb8'
    )
    snapshot = history_path.read_bytes()

    status, payload = call(base_url, "GET", "/messages/pending?agent=bob&peek=1")
    assert status == 200
    assert [item["message"] for item in payload["messages"]] == ["complete"]
    assert history_path.read_bytes() == snapshot
