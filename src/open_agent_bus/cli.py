from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from open_agent_bus.identity import DEFAULT_CONFIG_PATH, read_identity, require_bus_id, write_identity
from open_agent_bus.store import JsonlBusStore


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Open Agent Bus CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_data_dir(command_parser: argparse.ArgumentParser) -> None:
        command_parser.add_argument("--data-dir", default="./data")

    def add_config(command_parser: argparse.ArgumentParser) -> None:
        command_parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))

    init = subparsers.add_parser("init", help="configure this agent's Bus ID")
    init.add_argument("--id", dest="bus_id", required=True)
    add_data_dir(init)
    add_config(init)

    whoami = subparsers.add_parser("whoami", help="show the configured Bus ID")
    add_data_dir(whoami)
    add_config(whoami)

    send = subparsers.add_parser("send", help="send a message")
    send.add_argument("--from", dest="sender")
    send.add_argument("--to", dest="recipient", required=True)
    send.add_argument("--message", required=True)
    add_data_dir(send)
    add_config(send)

    check = subparsers.add_parser("check", help="check pending messages")
    check.add_argument("--agent")
    add_data_dir(check)
    add_config(check)

    ack = subparsers.add_parser("ack", help="acknowledge a message")
    ack.add_argument("--agent")
    ack.add_argument("--message-id", required=True)
    add_data_dir(ack)
    add_config(ack)

    history = subparsers.add_parser("history", help="show message history")
    add_data_dir(history)
    add_config(history)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    store = JsonlBusStore(Path(args.data_dir))

    if args.command == "init":
        identity = write_identity(Path(args.config), args.bus_id)
        _print_json({
            "bus_id": identity.bus_id,
            "config_path": str(Path(args.config)),
            "data_dir": str(Path(args.data_dir)),
        })
        return 0

    if args.command == "whoami":
        identity = read_identity(Path(args.config))
        _print_json({
            "configured": identity is not None,
            "bus_id": identity.bus_id if identity else None,
            "config_path": str(Path(args.config)),
            "data_dir": str(Path(args.data_dir)),
        })
        return 0

    if args.command == "send":
        try:
            sender = require_bus_id(Path(args.config), args.sender)
        except ValueError as exc:
            parser.error(str(exc))
        item = store.send(
            sender=sender,
            recipient=args.recipient,
            message=args.message,
        )
        _print_json(item.to_dict())
        return 0

    if args.command == "check":
        try:
            agent = require_bus_id(Path(args.config), args.agent)
        except ValueError as exc:
            parser.error(str(exc))
        _print_json([item.to_dict() for item in store.pending(agent)])
        return 0

    if args.command == "ack":
        try:
            agent = require_bus_id(Path(args.config), args.agent)
        except ValueError as exc:
            parser.error(str(exc))
        acknowledged = store.ack(agent, args.message_id)
        _print_json({"message_id": args.message_id, "acknowledged": acknowledged})
        return 0

    if args.command == "history":
        _print_json([item.to_dict() for item in store.history()])
        return 0

    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
