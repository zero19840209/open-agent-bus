import json
import subprocess
import sys


def run_cli(data_dir, config_path, *args):
    command = [
        sys.executable,
        "-m",
        "open_agent_bus.cli",
        *args,
    ]
    if args and args[0] not in {"init", "whoami"}:
        command.append("--offline")
    command += [
        "--data-dir",
        str(data_dir),
        "--config",
        str(config_path),
    ]
    return subprocess.run(command, capture_output=True, text=True, check=True)


def test_init_whoami_and_default_identity(tmp_path):
    data_dir = tmp_path / "data"
    config_path = tmp_path / "identity.json"

    initialized = run_cli(data_dir, config_path, "init", "--id", "alice")
    payload = json.loads(initialized.stdout)
    assert payload["bus_id"] == "alice"
    assert config_path.exists()

    whoami = run_cli(data_dir, config_path, "whoami")
    identity = json.loads(whoami.stdout)
    assert identity["bus_id"] == "alice"
    assert identity["configured"] is True

    sent = run_cli(data_dir, config_path, "send", "--to", "bob", "--message", "hello")
    message = json.loads(sent.stdout)
    assert message["sender"] == "alice"

    run_cli(data_dir, config_path, "init", "--id", "bob")
    check = run_cli(data_dir, config_path, "check")
    pending = json.loads(check.stdout)
    assert pending[0]["recipient"] == "bob"

    ack = run_cli(data_dir, config_path, "ack", "--message-id", pending[0]["message_id"])
    assert json.loads(ack.stdout)["acknowledged"] is True


def test_override_identity_still_works(tmp_path):
    data_dir = tmp_path / "data"
    config_path = tmp_path / "identity.json"
    run_cli(data_dir, config_path, "init", "--id", "alice")

    sent = run_cli(
        data_dir,
        config_path,
        "send",
        "--from",
        "carol",
        "--to",
        "bob",
        "--message",
        "override",
    )
    assert json.loads(sent.stdout)["sender"] == "carol"


def test_missing_identity_has_actionable_error(tmp_path):
    command = [
        sys.executable,
        "-m",
        "open_agent_bus.cli",
        "send",
        "--to",
        "bob",
        "--message",
        "hello",
        "--data-dir",
        str(tmp_path / "data"),
        "--config",
        str(tmp_path / "missing.json"),
    ]
    result = subprocess.run(command, capture_output=True, text=True)

    assert result.returncode == 2
    assert "open-agent-bus init --id <bus_id>" in result.stderr
