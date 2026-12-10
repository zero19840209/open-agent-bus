from __future__ import annotations

import json
import os
import socket
import sys
import time
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from open_agent_bus import __version__
from open_agent_bus.store import (
    JsonlBusStore,
    MessageConflictError,
    _clean_id,
)

MAX_BODY_BYTES = 1024 * 1024
DEFAULT_PORT = 8765
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def normalize_bind_host(host: str) -> str:
    value = (host or "").strip()
    if value not in LOOPBACK_HOSTS:
        raise ValueError("the HTTP service only binds to loopback (127.0.0.1)")
    return "127.0.0.1" if value in {"127.0.0.1", "localhost"} else "::1"


class BusHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second process bind an address that is
    # already listening, so two services can share a port while writing to
    # different data directories. Keep the option off there; POSIX needs it to
    # rebind a port whose connections are still in TIME_WAIT.
    allow_reuse_address = os.name != "nt"

    def __init__(self, server_address: tuple[str, int], store: JsonlBusStore):
        self.store = store
        super().__init__(server_address, BusRequestHandler)


class BusRequestHandler(BaseHTTPRequestHandler):
    server_version = f"open-agent-bus/{__version__}"
    protocol_version = "HTTP/1.1"

    server: BusHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write(
            "%s - - [%s] %s\n"
            % (self.address_string(), self.log_date_time_string(), format % args)
        )

    def do_OPTIONS(self) -> None:
        self._send_error(
            ApiError(405, "method_not_allowed", "OPTIONS is not allowed"),
            extra_headers={"Allow": "GET, POST"},
        )

    def do_HEAD(self) -> None:
        self._send_error(ApiError(405, "method_not_allowed", "method not allowed"))

    def do_GET(self) -> None:
        self._body_consumed = False
        try:
            self._guard_request()
            self._route_get()
        except ApiError as exc:
            self._send_error(exc)
        except Exception:  # pragma: no cover - defensive
            self._log_internal_error()
            self._send_error(ApiError(500, "internal_error", "internal server error"))

    def do_POST(self) -> None:
        self._body_consumed = False
        try:
            self._guard_request()
            self._route_post()
        except ApiError as exc:
            self._send_error(exc)
        except Exception:  # pragma: no cover - defensive
            self._log_internal_error()
            self._send_error(ApiError(500, "internal_error", "internal server error"))

    def do_PUT(self) -> None:
        self._send_error(ApiError(405, "method_not_allowed", "method not allowed"))

    def do_DELETE(self) -> None:
        self._send_error(ApiError(405, "method_not_allowed", "method not allowed"))

    def do_PATCH(self) -> None:
        self._send_error(ApiError(405, "method_not_allowed", "method not allowed"))

    # -- security -------------------------------------------------------

    def _guard_request(self) -> None:
        if self.headers.get("Origin") is not None:
            raise ApiError(403, "forbidden", "browser origins are not allowed")

        host = (self.headers.get("Host") or "").strip().lower()
        port = self.server.server_address[1]
        allowed = {
            f"127.0.0.1:{port}",
            f"localhost:{port}",
            f"[::1]:{port}",
        }
        if host not in allowed:
            raise ApiError(403, "forbidden", "unexpected Host header")

    # -- routing --------------------------------------------------------

    def _route_get(self) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query, keep_blank_values=True)

        if path == "/status":
            counts = self.server.store.counts()
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "service": "open-agent-bus",
                    "version": __version__,
                    "protocol": 1,
                    "data_dir": str(self.server.store.data_dir.resolve()),
                    "counts": counts,
                },
            )
            return

        if path == "/messages/pending":
            # GET is intentionally side-effect free. Marking messages as
            # delivered is POST /messages/pending, so a cross-site image or
            # link cannot change state.
            agent = self._one(query, "agent")
            if not agent:
                raise ApiError(400, "bad_request", "agent is required")
            messages = self.server.store.pending(agent, peek=True)
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "agent": agent,
                    "peek": True,
                    "count": len(messages),
                    "messages": [item.to_dict() for item in messages],
                },
            )
            return

        if path == "/messages/history":
            limit = self._limit(query)
            messages = self.server.store.history(limit=limit)
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "count": len(messages),
                    "messages": [item.to_dict() for item in messages],
                },
            )
            return

        raise ApiError(404, "not_found", "not found")

    def _route_post(self) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path.rstrip("/") or "/"

        if path == "/messages":
            payload = self._read_json()
            sender = self._required(payload, "sender")
            recipient = self._required(payload, "recipient")
            message = self._required(payload, "message")
            message_id = payload.get("message_id")
            if message_id is not None and not isinstance(message_id, str):
                raise ApiError(400, "bad_request", "message_id must be a string")

            try:
                item, created = self.server.store.send_message(
                    sender=sender,
                    recipient=recipient,
                    message=message,
                    message_id=message_id,
                )
            except MessageConflictError as exc:
                raise ApiError(409, "conflict", str(exc)) from exc
            except ValueError as exc:
                raise ApiError(400, "bad_request", str(exc)) from exc

            self._send_json(
                HTTPStatus.CREATED if created else HTTPStatus.OK,
                {"ok": True, "created": created, "message": item.to_dict()},
            )
            return

        if path == "/messages/pending":
            payload = self._read_json()
            agent = self._required(payload, "agent")
            try:
                messages = self.server.store.pending(agent, peek=False)
            except ValueError as exc:
                raise ApiError(400, "bad_request", str(exc)) from exc
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "agent": agent,
                    "peek": False,
                    "count": len(messages),
                    "messages": [item.to_dict() for item in messages],
                },
            )
            return

        if path.startswith("/messages/") and path.endswith("/ack"):
            raw_id = unquote(path[len("/messages/") : -len("/ack")]).strip("/")
            if not raw_id:
                raise ApiError(400, "bad_request", "message_id is required")
            payload = self._read_json()
            agent = self._required(payload, "agent")

            try:
                existing = self.server.store.get(raw_id)
                if existing is None:
                    raise ApiError(404, "not_found", "message not found")
                if existing.recipient != _clean_id(agent, "agent"):
                    raise ApiError(403, "forbidden", "agent is not the recipient")
                already = existing.acknowledged
                self.server.store.ack(agent, raw_id)
            except ApiError:
                raise
            except ValueError as exc:
                raise ApiError(400, "bad_request", str(exc)) from exc

            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "message_id": raw_id,
                    "acknowledged": True,
                    "already_acknowledged": already,
                },
            )
            return

        raise ApiError(404, "not_found", "not found")

    # -- helpers --------------------------------------------------------

    def _read_json(self) -> dict[str, Any]:
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            raise ApiError(415, "unsupported_media_type", "Content-Type must be application/json")

        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            raise ApiError(411, "length_required", "Content-Length is required")

        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise ApiError(411, "length_required", "Content-Length is required")
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ApiError(400, "bad_request", "invalid Content-Length") from exc
        if length < 0:
            raise ApiError(400, "bad_request", "invalid Content-Length")
        if length > MAX_BODY_BYTES:
            # Drain a bounded amount before answering so the client receives the
            # 413 instead of a TCP reset while it is still sending.
            self.rfile.read(min(length, MAX_BODY_BYTES + 1))
            self._body_consumed = True
            self.close_connection = True
            raise ApiError(413, "payload_too_large", "request body exceeds 1 MiB")

        raw = self.rfile.read(length)
        self._body_consumed = True
        if not raw:
            raise ApiError(400, "bad_request", "request body is required")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError(400, "bad_request", "request body must be JSON") from exc
        if not isinstance(payload, dict):
            raise ApiError(400, "bad_request", "request body must be a JSON object")
        return payload

    @staticmethod
    def _one(query: dict[str, list[str]], key: str) -> str | None:
        values = query.get(key)
        return values[0] if values else None

    def _limit(self, query: dict[str, list[str]]) -> int | None:
        raw = self._one(query, "limit")
        if raw is None or raw == "":
            return None
        try:
            limit = int(raw)
        except ValueError as exc:
            raise ApiError(400, "bad_request", "limit must be an integer") from exc
        if limit < 1 or limit > 1000:
            raise ApiError(400, "bad_request", "limit must be between 1 and 1000")
        return limit

    @staticmethod
    def _required(payload: dict[str, Any], key: str) -> str:
        value = payload.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ApiError(400, "bad_request", f"{key} is required")
        return value

    def _send_error(
        self,
        exc: ApiError,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        # An unread request body would otherwise be parsed as the next request
        # on a keep-alive connection (request smuggling). Consume a bounded
        # amount, then close the connection unconditionally.
        self._drain_body()
        self._send_json(
            exc.status,
            {"ok": False, "error": {"code": exc.code, "message": exc.message}},
            extra_headers=extra_headers,
            close_connection=True,
        )

    def _drain_body(self) -> None:
        if self.command not in {"POST", "PUT", "PATCH"}:
            return
        if getattr(self, "_body_consumed", False):
            return
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            return
        try:
            length = int(raw_length)
        except ValueError:
            return
        remaining = min(length, MAX_BODY_BYTES + 1)
        if remaining <= 0:
            return
        deadline = time.monotonic() + 0.5
        try:
            previous_timeout = self.connection.gettimeout()
        except OSError:
            previous_timeout = None
        try:
            while remaining > 0:
                timeout = deadline - time.monotonic()
                if timeout <= 0:
                    break
                try:
                    self.connection.settimeout(timeout)
                    chunk = self.rfile.read(min(remaining, 65536))
                except OSError:
                    break
                if not chunk:
                    break
                remaining -= len(chunk)
        finally:
            try:
                self.connection.settimeout(previous_timeout)
            except OSError:
                pass

    def _log_internal_error(self) -> None:
        traceback.print_exc(file=sys.stderr)

    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        *,
        extra_headers: dict[str, str] | None = None,
        close_connection: bool = False,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = dict(extra_headers or {})
        if close_connection:
            self.close_connection = True
            headers["Connection"] = "close"
        try:
            self.send_response(int(status))
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass


def create_server(
    data_dir: Path | str,
    *,
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
) -> BusHTTPServer:
    bind_host = normalize_bind_host(host)
    store = JsonlBusStore(Path(data_dir))
    family = socket.AF_INET6 if bind_host == "::1" else socket.AF_INET
    BusHTTPServer.address_family = family
    return BusHTTPServer((bind_host, port), store)


def serve(
    data_dir: Path | str,
    *,
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
) -> None:
    server = create_server(data_dir, host=host, port=port)
    bound_host, bound_port = server.server_address[:2]
    print(
        json.dumps(
            {
                "ok": True,
                "service": "open-agent-bus",
                "version": __version__,
                "url": (
                    f"http://[{bound_host}]:{bound_port}"
                    if ":" in str(bound_host)
                    else f"http://{bound_host}:{bound_port}"
                ),
                "data_dir": str(Path(data_dir).resolve()),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
