from __future__ import annotations

import json
import socket
import subprocess
import sys
import threading
import time

import pytest

from open_agent_bus.service import create_server
from open_agent_bus.store import JsonlBusStore


def run_cli(data_dir, config_path, *args, check=True):
    command = [
        sys.executable,
        "-m",
        "open_agent_bus.cli",
        *args,
        "--data-dir",
        str(data_dir),
        "--config",
        str(config_path),
    ]
    return subprocess.run(command, capture_output=True, text=True, check=check)


@pytest.fixture()
def service(tmp_path):
    data_dir = tmp_path / "data"
    server = create_server(data_dir, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield base_url, data_dir
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_cli_uses_http_service(service, tmp_path):
    base_url, data_dir = service
    config_path = tmp_path / "identity.json"
    run_cli(data_dir, config_path, "init", "--id", "alice")

    sent = run_cli(
        data_dir,
        config_path,
        "send",
        "--to",
        "bob",
        "--message",
        "through service",
        "--service-url",
        base_url,
    )
    message = json.loads(sent.stdout)
    assert message["sender"] == "alice"

    pending = run_cli(
        data_dir,
        config_path,
        "check",
        "--agent",
        "bob",
        "--service-url",
        base_url,
    )
    items = json.loads(pending.stdout)
    assert len(items) == 1
    assert items[0]["message"] == "through service"
    assert items[0]["delivered"] is True

    acked = run_cli(
        data_dir,
        config_path,
        "ack",
        "--agent",
        "bob",
        "--message-id",
        message["message_id"],
        "--service-url",
        base_url,
    )
    assert json.loads(acked.stdout)["acknowledged"] is True

    history = run_cli(
        data_dir,
        config_path,
        "history",
        "--service-url",
        base_url,
    )
    assert json.loads(history.stdout)[0]["acknowledged"] is True
    assert (data_dir / "history.jsonl").exists()


def test_cli_falls_back_when_service_is_not_listening(service, tmp_path):
    base_url, data_dir = service
    config_path = tmp_path / "identity.json"
    run_cli(data_dir, config_path, "init", "--id", "alice")

    run_cli(
        data_dir,
        config_path,
        "send",
        "--to",
        "bob",
        "--message",
        "sent before shutdown",
        "--service-url",
        base_url,
    )

    # Use a URL with no listener on a closed ephemeral port rather than
    # depending on fixture teardown order.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        closed_port = probe.getsockname()[1]

    sent = run_cli(
        data_dir,
        config_path,
        "send",
        "--to",
        "bob",
        "--message",
        "written locally",
        "--service-url",
        f"http://127.0.0.1:{closed_port}",
    )
    assert json.loads(sent.stdout)["message"] == "written locally"
    assert len(JsonlBusStore(data_dir).history()) == 2

    check = run_cli(
        data_dir,
        config_path,
        "check",
        "--agent",
        "bob",
        "--service-url",
        f"http://127.0.0.1:{closed_port}",
    )
    assert len(json.loads(check.stdout)) == 2


def test_cli_peek_does_not_mark_delivered(service, tmp_path):
    base_url, data_dir = service
    config_path = tmp_path / "identity.json"
    run_cli(data_dir, config_path, "init", "--id", "alice")

    run_cli(
        data_dir,
        config_path,
        "send",
        "--to",
        "bob",
        "--message",
        "peek me",
        "--service-url",
        base_url,
    )

    peeked = json.loads(
        run_cli(
            data_dir,
            config_path,
            "check",
            "--agent",
            "bob",
            "--peek",
            "--service-url",
            base_url,
        ).stdout
    )
    assert peeked[0]["delivered"] is False

    read = json.loads(
        run_cli(
            data_dir,
            config_path,
            "check",
            "--agent",
            "bob",
            "--service-url",
            base_url,
        ).stdout
    )
    assert read[0]["delivered"] is True


def test_offline_flag_skips_service(service, tmp_path):
    base_url, data_dir = service
    config_path = tmp_path / "identity.json"
    run_cli(data_dir, config_path, "init", "--id", "alice")

    run_cli(
        data_dir,
        config_path,
        "send",
        "--to",
        "bob",
        "--message",
        "offline",
        "--offline",
        "--service-url",
        base_url,
    )
    _status = JsonlBusStore(data_dir).history()
    assert len(_status) == 1


def test_timeout_does_not_fall_back_or_duplicate(tmp_path):
    data_dir = tmp_path / "data"
    config_path = tmp_path / "identity.json"
    run_cli(data_dir, config_path, "init", "--id", "alice")

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    accepted = []

    def hang() -> None:
        try:
            connection, _address = listener.accept()
            accepted.append(connection)
            time.sleep(10)
        except OSError:
            pass
        finally:
            listener.close()
            for connection in accepted:
                connection.close()

    thread = threading.Thread(target=hang, daemon=True)
    thread.start()
    try:
        result = run_cli(
            data_dir,
            config_path,
            "send",
            "--to",
            "bob",
            "--message",
            "must not write",
            "--service-url",
            f"http://127.0.0.1:{port}",
            check=False,
        )
    finally:
        listener.close()
        thread.join(timeout=2)

    assert result.returncode == 1
    assert "timed out" in result.stdout
    assert JsonlBusStore(data_dir).history() == []


def test_failed_send_prints_message_id_for_retry(service, tmp_path):
    base_url, data_dir = service
    config_path = tmp_path / "identity.json"
    run_cli(data_dir, config_path, "init", "--id", "alice")

    run_cli(
        data_dir,
        config_path,
        "send",
        "--to",
        "bob",
        "--message",
        "first",
        "--message-id",
        "msg_fixed",
        "--service-url",
        base_url,
    )

    failed = run_cli(
        data_dir,
        config_path,
        "send",
        "--to",
        "bob",
        "--message",
        "conflicting",
        "--message-id",
        "msg_fixed",
        "--service-url",
        base_url,
        check=False,
    )

    assert failed.returncode == 1
    payload = json.loads(failed.stdout)
    assert payload["message_id"] == "msg_fixed"
    assert payload["error"]["code"] == "conflict"


def test_truncated_success_response_keeps_message_id_and_does_not_fall_back(tmp_path):
    data_dir = tmp_path / "data"
    config_path = tmp_path / "identity.json"
    run_cli(data_dir, config_path, "init", "--id", "alice")

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def stub() -> None:
        try:
            connection, _address = listener.accept()
            connection.recv(65536)
            connection.sendall(
                b"HTTP/1.1 201 Created\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: 200\r\n"
                b"\r\n"
                b'{"ok": true, "created": true,'
            )
            connection.close()
        finally:
            listener.close()

    thread = threading.Thread(target=stub, daemon=True)
    thread.start()
    try:
        result = run_cli(
            data_dir,
            config_path,
            "send",
            "--to",
            "bob",
            "--message",
            "maybe delivered",
            "--message-id",
            "msg_truncated",
            "--service-url",
            f"http://127.0.0.1:{port}",
            check=False,
        )
    finally:
        thread.join(timeout=5)

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["message_id"] == "msg_truncated"
    assert "truncated" in payload["error"]["message"]
    assert "Traceback" not in result.stderr
    assert JsonlBusStore(data_dir).history() == []


def test_offline_rejects_whitespace_only_message(tmp_path):
    data_dir = tmp_path / "data"
    config_path = tmp_path / "identity.json"
    run_cli(data_dir, config_path, "init", "--id", "alice")

    result = run_cli(
        data_dir,
        config_path,
        "send",
        "--to",
        "bob",
        "--message",
        "   ",
        "--offline",
        check=False,
    )

    assert result.returncode != 0
    assert JsonlBusStore(data_dir).history() == []
