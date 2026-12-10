# Open Agent Bus

Open Agent Bus is a lightweight local/self-hosted message bus for coordinating AI agents across terminals, tools, and machines.

It provides a small communication layer for agent teams:

- send a message to another agent
- check pending messages
- acknowledge received messages
- inspect local history
- run a fake Alice/Bob demo

## Status

Early extraction MVP. Local CLI mode works on its own, and an optional
loopback HTTP service is available for tools that want one shared bus process.

This repository is licensed under Apache-2.0 but is not published yet. Publication is gated on the maintainer's explicit approval.

## Quickstart

Install the CLI, then configure a local Bus ID. The Bus ID is the transport
identity used by Open Agent Bus; it is not tied to any employee badge or private
workspace.

```powershell
python -m pip install -e .
open-agent-bus init --id alice
open-agent-bus whoami
open-agent-bus send --to bob --message "hello bob"
open-agent-bus history
```

To receive messages as another local identity:

```powershell
open-agent-bus init --id bob
open-agent-bus check
open-agent-bus ack --message-id <message-id>
open-agent-bus history
```

You can still override the sender or recipient identity explicitly:

```powershell
open-agent-bus send --from alice --to bob --message "manual override"
open-agent-bus check --agent bob
```

## Local HTTP Service (optional)

Run one local service and point CLI commands at it. The service listens on
`127.0.0.1` only and stores messages in the same JSONL data directory.

```powershell
open-agent-bus serve --data-dir ./data --port 8765
open-agent-bus send --to bob --message "hello" --service-url http://127.0.0.1:8765
open-agent-bus check --agent bob --service-url http://127.0.0.1:8765
```

If the service is not running, the CLI falls back to the local store in the
same `--data-dir`. See [Local HTTP Service](docs/http-service.md) for endpoints,
response shapes, read/peek semantics, and the browser-origin boundary.

## Alice/Bob Demo

Run a complete fake-agent roundtrip:

```powershell
python -m pip install -e .
python examples/demo_roundtrip.py
```

Or run the two demo agents separately:

```powershell
python -m pip install -e .
python examples/alice_agent.py
python examples/bob_agent.py --ack
```

## Testing

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
python examples/demo_roundtrip.py --data-dir ./demo-data
```

## What This Is Not

- Not a remote command execution system.
- Not an AI memory database.
- Not an issue tracker.
- Not tied to any private workspace.

## Security Boundary

The bus stores and routes messages. It does not execute message contents.

Do not commit runtime queues, local databases, `.env`, logs, or real production conversation history.
Do not commit `.open-agent-bus/config.json`; it is local identity state.

## Documentation

- [Architecture](docs/architecture.md)
- [Protocol](docs/protocol.md)
- [Security Boundary](docs/security-boundary.md)
- [Deployment](docs/deployment.md)
- [Local HTTP Service](docs/http-service.md)

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
