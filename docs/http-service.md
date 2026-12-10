# Local HTTP Service (v1.1)

Status: implemented in v1.1. The service is optional: the CLI works without it
and falls back to the local store when the service is not running.

The service keeps messages in the same append-only JSONL store as local mode.
It is a transport layer, not a second database.

## Scope

- Loopback only. The default and only supported bind address is `127.0.0.1`.
- JSON over HTTP. Messages are data; nothing is executed.
- One data directory shared by the service and CLI processes on the same
  machine. Point both at the same `--data-dir`.
- No accounts, tokens, groups, channels, or employee directories in v1.

## Start

```powershell
open-agent-bus serve --data-dir ./data --port 8765
```

Defaults:

- bind: `127.0.0.1`
- port: `OPEN_AGENT_BUS_PORT` or `8765`
- data: `./data`

A non-loopback `--host` is rejected at startup.

## Base URL and errors

```text
http://127.0.0.1:8765
```

Every response is JSON with `Content-Type: application/json; charset=utf-8`.

Errors use one shape:

```json
{"ok": false, "error": {"code": "bad_request", "message": "agent is required"}}
```

Error responses always carry `Connection: close` and close the TCP connection.
This prevents an unread request body from being parsed as a second request on a
keep-alive connection.

| Status | Code | When |
|---|---|---|
| 400 | `bad_request` | Missing or invalid parameter |
| 403 | `forbidden` | Browser-origin request, bad Host, or ack by a non-owner |
| 404 | `not_found` | Unknown message id or path |
| 405 | `method_not_allowed` | Wrong method, including `OPTIONS` |
| 409 | `conflict` | Reused message id with different content |
| 411 | `length_required` | POST without `Content-Length` |
| 413 | `payload_too_large` | Body above 1 MiB |
| 415 | `unsupported_media_type` | POST body without `application/json` |
| 500 | `internal_error` | Unexpected server failure |

## Endpoints

### `GET /status`

Read-only service information. `data_dir` is the resolved absolute path of the
store, so a client can confirm it is talking to the intended data directory.

```json
{
  "ok": true,
  "service": "open-agent-bus",
  "version": "0.1.0",
  "protocol": 1,
  "data_dir": "/home/alice/bus-data",
  "counts": {"messages": 3, "pending": 2}
}
```

### `POST /messages`

Send one message.

```json
{
  "sender": "alice",
  "recipient": "bob",
  "message": "hello bob",
  "message_id": "msg_optional_client_id"
}
```

- `sender`, `recipient`, `message` are required non-empty strings.
- `message_id` is optional. If omitted the server generates `msg_<16 hex>`.
  A client may supply its own id to retry safely.
- If the id already exists with identical `sender`, `recipient`, and `message`,
  the call is idempotent and returns `200` with `created: false`.
- If the id exists with different content, returns `409 conflict`.

```json
{
  "ok": true,
  "created": true,
  "message": {
    "message_id": "msg_optional_client_id",
    "sender": "alice",
    "recipient": "bob",
    "message": "hello bob",
    "created_at": "2026-01-01T00:00:00+00:00",
    "delivered": false,
    "acknowledged": false
  }
}
```

Status: `201` when created, `200` when the same id was already present.

### `GET /messages/pending?agent=bob`

Return unacknowledged messages for one recipient, oldest first, without changing
any state. This is the peek operation. The `peek` query parameter is accepted for
compatibility, but GET never mutates state.

- `agent` is required.
- A cross-site image, link, or navigation can only hit this read-only endpoint.

```json
{
  "ok": true,
  "agent": "bob",
  "peek": true,
  "count": 1,
  "messages": [...]
}
```

### `POST /messages/pending`

Read pending messages and clear their **unread** marker.

```json
{"agent": "bob"}
```

- `delivered` is set to `true` for the returned messages.
- The message stays in the pending queue until it is acknowledged.
- "Read-and-clear" means **clearing the unread delivery flag, not deleting the
  message**. Acknowledging is the only way a message leaves the pending queue.
  This keeps local mode crash-safe and avoids losing a message between reading
  and acknowledging it.
- Repeating this call returns the same messages (at-least-once); consumers
  deduplicate by `message_id`.
- Using POST for the state change means a browser cannot trigger it with an
  image or form without a CORS preflight, which this service rejects.

```json
{
  "ok": true,
  "agent": "bob",
  "peek": false,
  "count": 1,
  "messages": [
    {
      "message_id": "msg_...",
      "sender": "alice",
      "recipient": "bob",
      "message": "hello bob",
      "created_at": "2026-01-01T00:00:00+00:00",
      "delivered": true,
      "acknowledged": false
    }
  ]
}
```

### `POST /messages/{message_id}/ack`

```json
{"agent": "bob"}
```

Acknowledges one message for its recipient and removes it from pending.

```json
{"ok": true, "message_id": "msg_...", "acknowledged": true, "already_acknowledged": false}
```

- `404 not_found` if the id does not exist.
- `403 forbidden` if `agent` is not the recipient.
- Acknowledging twice is idempotent: `acknowledged: true` with
  `already_acknowledged: true`.

### `GET /messages/history?limit=100`

Return messages oldest first.

- `limit` is optional, `1..1000`; it returns the most recent N messages,
  still ordered oldest first.
- `count` is the number of returned messages.

```json
{"ok": true, "count": 1, "messages": [{"message_id": "msg_..."}]}
```

## Browser and cross-site protection

The service is designed for command-line clients on the same machine.

- It binds to `127.0.0.1` only. `--host` rejects anything else.
- `Host` must be `127.0.0.1:<port>`, `localhost:<port>`, or `[::1]:<port>`.
  This blocks DNS-rebinding attacks that resolve a public name to loopback.
- Any request carrying an `Origin` header is rejected with `403`. The service
  serves no HTML and has no legitimate browser origin, so rejecting every
  origin is the simplest safe rule.
- State changes use POST with a JSON body. GET endpoints are read-only, so a
  cross-site image or navigation cannot mutate messages.
- No CORS headers are ever sent, including no `Access-Control-Allow-Origin`.
- `OPTIONS` is rejected with `405`, so browser preflights do not succeed.
- `POST` requires `Content-Type: application/json`, which forces a CORS
  preflight for cross-site browser requests.
- Request bodies are capped at 1 MiB.
- There is no authentication in v1; loopback binding plus the rules above are
  the boundary. Do not expose this port through a proxy, tunnel, or firewall
  rule.

## CLI behavior and fallback

The CLI sends, checks, acknowledges, and reads history through the service when
it is available.

Order of precedence for the service URL:

1. `--service-url`
2. `OPEN_AGENT_BUS_SERVICE_URL`
3. `http://127.0.0.1:8765`

Rules:

- The service URL must point to loopback (`127.0.0.1`, `localhost`, or `::1`);
  any other host is rejected before a request is made. v1 does not talk across
  machines.
- Automatic redirects are refused. No v1 endpoint returns one, and following a
  `Location` would bypass the loopback rule applied to the original request.
- `init` and `whoami` are local only. They touch identity config, not messages.
- Message commands try the service first unless `--offline` is passed.
- If the service is not listening (`connection refused`), the CLI falls back to
  the local store in the same `--data-dir`.
- Timeouts, connection resets, truncated responses, and HTTP error responses do
  **not** trigger a fallback. The command fails and can be retried safely,
  because:
  - `send` uses a client-generated message id and the store treats that id as
    idempotent. To retry the same logical send, pass `--message-id` with the id
    printed by the failed attempt; rerunning with a new id is a new message;
  - `ack` is idempotent;
  - reads never remove messages.
- `check` without `--peek` uses `POST /messages/pending` and marks messages as
  delivered; `check --peek` uses the read-only GET and does not change state.
- If the service is running with a different data directory than the CLI, the
  two processes do not share messages. Keep `--data-dir` identical.

## Concurrency and durability

The service and CLI fallback may write to the same data directory at the same
time; for example, an agent runs a CLI command while the service is starting.

- Every read-modify-write operation takes an exclusive OS-level lock on
  `history.jsonl.lock` in the data directory (`fcntl.flock` on POSIX,
  `msvcrt.locking` on Windows). The OS releases the lock when the holder exits
  or is killed, so a crashed writer cannot leave a stale lock behind.
- Appends are single-line writes while holding the lock.
- Rewrites (acknowledgement state) go to a temp file and are atomically replaced
  with `os.replace`.
- `send` deduplicates by `message_id` inside the lock, so retries are safe
  across processes.

## Out of scope in v1

- Non-loopback bind, LAN, Tailscale, or public exposure.
- Authentication tokens or multi-user accounts.
- Remote command execution of any kind.
- Message groups, channels, issue tracking, or employee directories.
