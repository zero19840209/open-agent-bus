# Protocol

The message protocol is intentionally simple. The same semantics are exposed by
the local CLI and by the loopback HTTP service; see
[Local HTTP Service](http-service.md) for HTTP paths and response shapes.

## Message

```json
{
  "message_id": "msg_...",
  "sender": "alice",
  "recipient": "bob",
  "message": "hello bob",
  "created_at": "2026-01-01T00:00:00+00:00",
  "delivered": false,
  "acknowledged": false
}
```

## Commands

### Init

Configures the local Bus ID used by commands that omit their own sender or
agent identity.

```powershell
open-agent-bus init --id alice
```

### Whoami

Shows the configured local Bus ID and config path.

```powershell
open-agent-bus whoami
```

### Send

Creates a message from one agent to another.

```powershell
open-agent-bus send --to bob --message "hello"
```

Use `--from` only when intentionally overriding the configured Bus ID.

### Check

Reads pending messages for one agent.

```powershell
open-agent-bus check
```

Use `--agent` only when intentionally checking a different identity.

### Ack

Acknowledges a message so it no longer appears in pending messages.

```powershell
open-agent-bus ack --message-id msg_...
```

### History

Shows the local message history.

```powershell
open-agent-bus history
```

### Service

Runs the loopback HTTP transport over the same data directory.

```powershell
open-agent-bus serve --data-dir ./data --port 8765
```

Commands accept `--service-url` and fall back to the local store only when the
service is not listening. `check --peek` reads without marking messages as
delivered. See the HTTP service document for the read/peek contract.
