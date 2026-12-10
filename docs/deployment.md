# Deployment

Open Agent Bus should grow in layers. The first public version is local-first;
network transport is a later feature with stricter defaults.

## Local CLI Mode

Status: supported in the MVP.

The first MVP runs locally and writes to a local data directory. Each agent uses
the same data directory on one machine.

This is the safest mode for development and demos.

```powershell
$env:PYTHONPATH = "src"
python examples/demo_roundtrip.py --data-dir ./demo-data
```

Recommended defaults:

- keep `data/`, `demo-data/`, and runtime files out of git
- use fake demo identities for public examples
- use one explicit `--data-dir` per demo or test run
- delete demo runtime data before publishing examples

## Local HTTP Service Mode

Status: supported for loopback use in v1.1.

One server process can expose HTTP endpoints to multiple local agents on the
same machine. The v1.1 service binds `127.0.0.1` only and rejects non-loopback
hosts; LAN and private-network exposure remain future work.

Supported local requirements:

- explicit data directory shared with the CLI
- loopback bind address
- browser-origin rejection and no CORS
- JSON content type for writes
- no remote command execution

Implemented endpoints:

```text
GET  /status
POST /messages
GET  /messages/pending?agent=bob
POST /messages/pending
POST /messages/{message_id}/ack
GET  /messages/history
```

Safe default:

```text
bind = 127.0.0.1
auth = not included in v1; do not expose the port through a proxy or tunnel
```

See [Local HTTP Service](http-service.md) for the full contract.

## Tailscale Mode

Status: planned, recommended before public internet exposure.

A future self-hosted deployment can run over a private network such as Tailscale.
This lets agents on different machines talk to the same bus without exposing the
server to the public internet.

Recommended defaults:

- bind only to trusted interfaces
- require a token
- keep message history in a controlled data directory
- rotate tokens when sharing access
- use per-device tokens instead of one shared global token
- keep audit logs for message writes and acknowledgements

Example shape:

```text
laptop agent -> Tailscale private IP -> open-agent-bus server -> desktop agent
```

## Remote Worker Mode

Status: future work.

Remote workers should only read and write bus messages. They should not receive
arbitrary shell commands from the bus.

Allowed:

- send status updates
- request review
- acknowledge received messages
- attach plain text metadata

Not allowed:

- run arbitrary shell commands from a message
- download or execute code from a message
- expose local filesystem paths by default
- publish private conversation history

## Security Non-Goals

Open Agent Bus does not execute shell commands. Messages are data only.

The bus is not an authentication provider, not a secret manager, and not a
replacement for project-specific access control.
