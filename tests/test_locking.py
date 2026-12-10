from __future__ import annotations

import subprocess
import sys
import time

import pytest

from open_agent_bus.locking import LockTimeout, exclusive_lock


def test_lock_file_left_by_dead_process_does_not_block(tmp_path):
    lock = tmp_path / "history.jsonl.lock"
    lock.write_text("999999 deadbeef\n", encoding="ascii")

    with exclusive_lock(lock, timeout=0.5):
        pass


def test_lock_times_out_while_another_process_holds_it(tmp_path):
    lock = tmp_path / "history.jsonl.lock"
    script = (
        "import sys, time\n"
        "from open_agent_bus.locking import exclusive_lock\n"
        "with exclusive_lock(sys.argv[1], timeout=5):\n"
        "    print('locked', flush=True)\n"
        "    time.sleep(10)\n"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", script, str(lock)],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline().strip() == "locked"
        started = time.monotonic()
        with pytest.raises(LockTimeout):
            with exclusive_lock(lock, timeout=0.3):
                pass
        assert time.monotonic() - started < 5
    finally:
        holder.kill()
        holder.wait(timeout=10)
        if holder.stdout is not None:
            holder.stdout.close()
