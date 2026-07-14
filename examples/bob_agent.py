from __future__ import annotations

import argparse
import json
from pathlib import Path

from open_agent_bus.store import JsonlBusStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Demo Bob agent")
    parser.add_argument("--data-dir", default="./demo-data")
    parser.add_argument("--ack", action="store_true", help="acknowledge all pending messages")
    args = parser.parse_args(argv)

    store = JsonlBusStore(Path(args.data_dir))
    pending = store.pending("bob")

    if args.ack:
        for item in pending:
            store.ack("bob", item.message_id)

    result = {
        "agent": "bob",
        "pending_count": len(pending),
        "acknowledged": args.ack,
        "messages": [item.to_dict() for item in pending],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
