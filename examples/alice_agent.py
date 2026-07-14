from __future__ import annotations

import argparse
import json
from pathlib import Path

from open_agent_bus.store import JsonlBusStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Demo Alice agent")
    parser.add_argument("--data-dir", default="./demo-data")
    args = parser.parse_args(argv)

    store = JsonlBusStore(Path(args.data_dir))
    messages = [
        store.send(sender="alice", recipient="bob", message="hello bob"),
        store.send(sender="alice", recipient="bob", message="please review the demo plan"),
    ]

    print(json.dumps([item.to_dict() for item in messages], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
