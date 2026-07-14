from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from open_agent_bus.store import JsonlBusStore


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Open Agent Bus CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_data_dir(command_parser: argparse.ArgumentParser) -> None:
        command_parser.add_argument("--data-dir", default="./data")

    send = subparsers.add_parser("send", help="send a message")
    send.add_argument("--from", dest="sender", required=True)
    send.add_argument("--to", dest="recipient", required=True)
    send.add_argument("--message", required=True)
    add_data_dir(send)

    check = subparsers.add_parser("check", help="check pending messages")
    check.add_argument("--agent", required=True)
    add_data_dir(check)

    ack = subparsers.add_parser("ack", help="acknowledge a message")
    ack.add_argument("--agent", required=True)
    ack.add_argument("--message-id", required=True)
    add_data_dir(ack)

    history = subparsers.add_parser("history", help="show message history")
    add_data_dir(history)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    store = JsonlBusStore(Path(args.data_dir))

    if args.command == "send":
        item = store.send(sender=args.sender, recipient=args.recipient, message=args.message)
        _print_json(item.to_dict())
        return 0

    if args.command == "check":
        _print_json([item.to_dict() for item in store.pending(args.agent)])
        return 0

    if args.command == "ack":
        acknowledged = store.ack(args.agent, args.message_id)
        _print_json({"message_id": args.message_id, "acknowledged": acknowledged})
        return 0

    if args.command == "history":
        _print_json([item.to_dict() for item in store.history()])
        return 0

    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
