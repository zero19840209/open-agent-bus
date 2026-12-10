from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

from open_agent_bus import __version__
from open_agent_bus import client
from open_agent_bus.identity import DEFAULT_CONFIG_PATH, read_identity, require_bus_id, write_identity
from open_agent_bus.service import DEFAULT_PORT, serve
from open_agent_bus.store import JsonlBusStore


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _print_error(exc: client.ServiceError, *, message_id: str | None = None) -> None:
    payload: dict[str, Any] = {
        "ok": False,
        "error": {
            "code": exc.code or "service_error",
            "message": str(exc),
        },
    }
    if exc.status is not None:
        payload["error"]["status"] = exc.status
    if message_id is not None:
        # The send may have reached the store; retry with this id so the
        # store's idempotency check prevents a duplicate.
        payload["message_id"] = message_id
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _response_field(result: dict[str, Any], key: str) -> Any:
    if key not in result:
        raise client.ServiceError(f"service response is missing '{key}'")
    return result[key]


def _new_message_id() -> str:
    return f"msg_{uuid4().hex[:16]}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Open Agent Bus CLI")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_data_dir(command_parser: argparse.ArgumentParser) -> None:
        command_parser.add_argument("--data-dir", default="./data")

    def add_config(command_parser: argparse.ArgumentParser) -> None:
        command_parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))

    def add_transport(command_parser: argparse.ArgumentParser) -> None:
        command_parser.add_argument(
            "--service-url",
            default=None,
            help="local Bus service URL (default: $OPEN_AGENT_BUS_SERVICE_URL or http://127.0.0.1:8765)",
        )
        command_parser.add_argument(
            "--offline",
            action="store_true",
            help="skip the HTTP service and use the local store directly",
        )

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
    send.add_argument(
        "--message-id",
        default=None,
        help="reuse a message id when retrying a failed send",
    )
    add_data_dir(send)
    add_config(send)
    add_transport(send)

    check = subparsers.add_parser("check", help="check pending messages")
    check.add_argument("--agent")
    check.add_argument(
        "--peek",
        action="store_true",
        help="read without marking messages as delivered",
    )
    add_data_dir(check)
    add_config(check)
    add_transport(check)

    ack = subparsers.add_parser("ack", help="acknowledge a message")
    ack.add_argument("--agent")
    ack.add_argument("--message-id", required=True)
    add_data_dir(ack)
    add_config(ack)
    add_transport(ack)

    history = subparsers.add_parser("history", help="show message history")
    history.add_argument("--limit", type=int, default=None)
    add_data_dir(history)
    add_config(history)
    add_transport(history)

    serve_parser = subparsers.add_parser("serve", help="run the loopback HTTP service")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("OPEN_AGENT_BUS_PORT", DEFAULT_PORT)),
    )
    add_data_dir(serve_parser)
    return parser


def _resolve_identity(args: argparse.Namespace, *, sender: bool = False) -> str:
    override = args.sender if sender else args.agent
    return require_bus_id(Path(args.config), override)


def _service_url(args: argparse.Namespace, parser: argparse.ArgumentParser) -> str | None:
    if args.offline:
        return None
    try:
        return client.resolve_service_url(args.service_url)
    except ValueError as exc:
        parser.error(str(exc))
        return None


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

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

    if args.command == "serve":
        if args.port < 0 or args.port > 65535:
            parser.error("--port must be between 0 and 65535")
        try:
            serve(Path(args.data_dir), host=args.host, port=args.port)
        except ValueError as exc:
            parser.error(str(exc))
        except OSError as exc:
            parser.error(f"cannot start service: {exc}")
        return 0

    store = JsonlBusStore(Path(args.data_dir))

    if args.command == "send":
        try:
            sender = _resolve_identity(args, sender=True)
        except ValueError as exc:
            parser.error(str(exc))
        service_url = _service_url(args, parser)
        message_id = args.message_id or _new_message_id()
        if service_url:
            try:
                result = client.send_message(
                    service_url,
                    sender=sender,
                    recipient=args.recipient,
                    message=args.message,
                    message_id=message_id,
                )
                _print_json(_response_field(result, "message"))
                return 0
            except client.ServiceUnavailable:
                pass
            except client.ServiceError as exc:
                _print_error(exc, message_id=message_id)
                return 1
        try:
            item = store.send(
                sender=sender,
                recipient=args.recipient,
                message=args.message,
                message_id=message_id,
            )
        except ValueError as exc:
            parser.error(str(exc))
        _print_json(item.to_dict())
        return 0

    if args.command == "check":
        try:
            agent = _resolve_identity(args)
        except ValueError as exc:
            parser.error(str(exc))
        service_url = _service_url(args, parser)
        if service_url:
            try:
                result = client.pending_messages(service_url, agent=agent, peek=args.peek)
                _print_json(_response_field(result, "messages"))
                return 0
            except client.ServiceUnavailable:
                pass
            except client.ServiceError as exc:
                _print_error(exc)
                return 1
        try:
            items = store.pending(agent, peek=args.peek)
        except ValueError as exc:
            parser.error(str(exc))
        _print_json([item.to_dict() for item in items])
        return 0

    if args.command == "ack":
        try:
            agent = _resolve_identity(args)
        except ValueError as exc:
            parser.error(str(exc))
        service_url = _service_url(args, parser)
        if service_url:
            try:
                result = client.acknowledge(
                    service_url,
                    agent=agent,
                    message_id=args.message_id,
                )
                _print_json({
                    "message_id": _response_field(result, "message_id"),
                    "acknowledged": _response_field(result, "acknowledged"),
                })
                return 0
            except client.ServiceUnavailable:
                pass
            except client.ServiceError as exc:
                _print_error(exc)
                return 1
        try:
            acknowledged = store.ack(agent, args.message_id)
        except ValueError as exc:
            parser.error(str(exc))
        _print_json({"message_id": args.message_id, "acknowledged": acknowledged})
        return 0

    if args.command == "history":
        if args.limit is not None and (args.limit < 1 or args.limit > 1000):
            parser.error("--limit must be between 1 and 1000")
        service_url = _service_url(args, parser)
        if service_url:
            try:
                result = client.history(service_url, limit=args.limit)
                _print_json(_response_field(result, "messages"))
                return 0
            except client.ServiceUnavailable:
                pass
            except client.ServiceError as exc:
                _print_error(exc)
                return 1
        _print_json([item.to_dict() for item in store.history(limit=args.limit)])
        return 0

    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
