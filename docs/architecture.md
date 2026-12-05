# Architecture

Open Agent Bus is a small message bus for AI agents.

The first public MVP has three parts:

1. A local store for messages.
2. A CLI for sending, checking, acknowledging, and reading history.
3. Example agents that demonstrate the message lifecycle.

```text
agent alice
  -> send message
  -> local bus store
  -> agent bob checks pending
  -> bob acknowledges message
  -> history remains inspectable
```

## Design Goals

- Keep the first version small.
- Make the demo runnable in minutes.
- Avoid private workspace assumptions.
- Avoid remote command execution.
- Allow a future HTTP server without requiring it for local mode.

## Release Layers

| Layer | Status | Purpose |
|---|---|---|
| v1 local CLI | MVP | Single-machine message lifecycle for demos and tests. |
| v1.1 local HTTP server | MVP | Multiple local tools or agents share one bus process. |
| v1.2 private network server | Planned | Agents on trusted machines communicate over LAN or Tailscale. |
| v2 remote worker bridge | Future | Remote workers communicate through messages without command execution. |

The MVP must not depend on server mode. Server mode should be an additive
transport layer over the same message semantics.

## Identity Model

The MVP has an independent Bus identity layer. A Bus ID is the transport
identity used for routing messages. It is not an employee badge, user account,
or project membership record.

Local CLI mode stores the configured Bus ID in:

```text
.open-agent-bus/config.json
```

Example:

```powershell
open-agent-bus init --id alice
open-agent-bus whoami
open-agent-bus send --to bob --message "hello"
```

Commands still accept explicit overrides such as `--from alice` or
`--agent bob`, but normal CLI usage should not require repeating your own Bus ID
on every command.

The v1.1 local HTTP service is a loopback-only transport over the same JSONL
store. It has no browser UI and rejects browser origins; see
[Local HTTP Service](http-service.md).

Future server mode should separate:

- `device_id`: which machine or runtime is connecting
- `agent_id`: which agent identity is sending or receiving
- `token_id`: which credential authorized the request
- `channel`: optional grouping for team or project messages

Do not use local OS usernames, private employee ids, or customer names in public
examples.

## Transport Boundary

Open Agent Bus transports message data. It should not become a remote execution
system.

Messages may contain:

- sender
- recipient
- text body
- created time
- delivery and acknowledgement state
- optional plain metadata in a later version

Messages must not automatically trigger:

- shell execution
- filesystem writes outside the bus data directory
- package installation
- credential access
- project deployment

## Deferred Capabilities

- HTTP server
- WebSocket UI
- MCP adapters
- runtime hooks
- presence heartbeat
- identity binding
- groups/channels
