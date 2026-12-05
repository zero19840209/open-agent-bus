import json
import subprocess
import sys


def run_cli(tmp_path, *args):
    command = [
        sys.executable,
        "-m",
        "open_agent_bus.cli",
        *args,
        "--offline",
        "--data-dir",
        str(tmp_path),
    ]
    return subprocess.run(command, capture_output=True, text=True, check=True)


def test_cli_send_check_ack_history(tmp_path):
    send = run_cli(tmp_path, "send", "--from", "alice", "--to", "bob", "--message", "hello")
    sent = json.loads(send.stdout)

    check = run_cli(tmp_path, "check", "--agent", "bob")
    pending = json.loads(check.stdout)
    assert pending[0]["message_id"] == sent["message_id"]

    ack = run_cli(tmp_path, "ack", "--agent", "bob", "--message-id", sent["message_id"])
    assert json.loads(ack.stdout)["acknowledged"] is True

    check_after_ack = run_cli(tmp_path, "check", "--agent", "bob")
    assert json.loads(check_after_ack.stdout) == []

    history = run_cli(tmp_path, "history")
    assert json.loads(history.stdout)[0]["acknowledged"] is True

