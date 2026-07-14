import json
import subprocess
import sys


def test_demo_roundtrip(tmp_path):
    command = [
        sys.executable,
        "examples/demo_roundtrip.py",
        "--data-dir",
        str(tmp_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    payload = json.loads(result.stdout)

    assert len(payload["sent_by_alice"]) == 2
    assert len(payload["received_by_bob"]) == 2
    assert all(item["acknowledged"] for item in payload["history_after_ack"])


def test_alice_and_bob_scripts(tmp_path):
    subprocess.run(
        [sys.executable, "examples/alice_agent.py", "--data-dir", str(tmp_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    bob = subprocess.run(
        [sys.executable, "examples/bob_agent.py", "--data-dir", str(tmp_path), "--ack"],
        capture_output=True,
        text=True,
        check=True,
    )

    payload = json.loads(bob.stdout)
    assert payload["agent"] == "bob"
    assert payload["pending_count"] == 2
    assert payload["acknowledged"] is True
