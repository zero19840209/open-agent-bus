# Open Agent Bus

Open Agent Bus is a lightweight local/self-hosted message bus for coordinating AI agents across terminals, tools, and machines.

It provides a small communication layer for agent teams:

- send a message to another agent
- check pending messages
- acknowledge received messages
- inspect local history
- run a fake Alice/Bob demo

## Status

Early extraction MVP. The first release focuses on local CLI mode.

This repository is licensed under Apache-2.0 but is not published yet. Publication is gated on the maintainer's explicit approval.

## Quickstart

```powershell
$env:PYTHONPATH = "src"
python -m open_agent_bus.cli send --from alice --to bob --message "hello bob"
python -m open_agent_bus.cli check --agent bob
python -m open_agent_bus.cli ack --agent bob --message-id <message-id>
python -m open_agent_bus.cli history
```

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

## Documentation

- [Architecture](docs/architecture.md)
- [Protocol](docs/protocol.md)
- [Security Boundary](docs/security-boundary.md)
- [Deployment](docs/deployment.md)

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
