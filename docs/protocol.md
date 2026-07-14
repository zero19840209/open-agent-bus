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

### Send

Creates a message from one agent to another.

```powershell
python -m open_agent_bus.cli send --from alice --to bob --message "hello"
```

### Check

Reads pending messages for one agent.

```powershell
python -m open_agent_bus.cli check --agent bob
```

### Ack

Acknowledges a message so it no longer appears in pending messages.

```powershell
python -m open_agent_bus.cli ack --agent bob --message-id msg_...
```

### History

Shows the local message history.

```powershell
python -m open_agent_bus.cli history
```

