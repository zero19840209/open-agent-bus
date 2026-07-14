from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from open_agent_bus.store import JsonlBusStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Alice/Bob Open Agent Bus demo")
    parser.add_argument("--data-dir", default="./demo-data")
    parser.add_argument("--keep-data", action="store_true")
    args = parser.parse_args(argv)

    data_dir = Path(args.data_dir)
    if data_dir.exists() and not args.keep_data:
        shutil.rmtree(data_dir)

    store = JsonlBusStore(data_dir)

    sent = [
        store.send(sender="alice", recipient="bob", message="hello bob"),
        store.send(sender="alice", recipient="bob", message="please review the demo plan"),
    ]
    pending = store.pending("bob")
    for item in pending:
        store.ack("bob", item.message_id)

    result = {
        "sent_by_alice": [item.to_dict() for item in sent],
        "received_by_bob": [item.to_dict() for item in pending],
        "history_after_ack": [item.to_dict() for item in store.history()],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
