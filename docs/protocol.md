# Protocol

The MVP protocol is intentionally simple.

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
