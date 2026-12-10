from __future__ import annotations

import errno
import json
import os
from http.client import HTTPException, IncompleteRead
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


DEFAULT_SERVICE_URL = "http://127.0.0.1:8765"
SERVICE_URL_ENV = "OPEN_AGENT_BUS_SERVICE_URL"
DEFAULT_TIMEOUT = 3.0
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

# The service is loopback-only, so never let http_proxy/https_proxy route it.
# An environment proxy would otherwise receive the message payload.
# Redirects are refused: no v1 endpoint needs one, and following a Location
# would bypass the loopback check applied to the original request.
class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = build_opener(ProxyHandler({}), _NoRedirectHandler())


class ServiceError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


class ServiceUnavailable(ServiceError):
    """The service is not listening; callers may fall back to the local store."""


def require_loopback_url(url: str) -> None:
    """Reject any destination that is not the local machine.

    v1 does not talk across machines, so every public client entry point
    validates this before the opener sees the URL.
    """
    host = urlsplit(url).hostname
    if host is None or host not in LOOPBACK_HOSTS:
        raise ValueError("service URL must point to loopback (127.0.0.1, localhost, or ::1)")


def resolve_service_url(explicit: str | None = None) -> str:
    value = (explicit or os.environ.get(SERVICE_URL_ENV) or DEFAULT_SERVICE_URL).strip()
    if not value:
        raise ValueError("service URL is empty")
    if not value.startswith(("http://", "https://")):
        raise ValueError("service URL must start with http:// or https://")
    require_loopback_url(value)
    return value.rstrip("/")


def _connection_refused(reason: BaseException | None) -> bool:
    if isinstance(reason, ConnectionRefusedError):
        return True
    if isinstance(reason, OSError) and reason.errno == errno.ECONNREFUSED:
        return True
    if isinstance(reason, OSError) and getattr(reason, "winerror", None) == 10061:
        return True
    return False


def request_json(
    base_url: str,
    method: str,
    path: str,
    *,
    payload: dict[str, Any] | None = None,
    query: dict[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    url = base_url.rstrip("/") + path
    require_loopback_url(url)
    if query:
        url = f"{url}?{urlencode(query)}"

    body = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = Request(url, data=body, headers=headers, method=method)
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            raw = response.read()
    except HTTPError as exc:
        try:
            raw = exc.read()
        except (IncompleteRead, OSError, TimeoutError, HTTPException) as read_exc:
            # The status line is already known and the request may have been
            # applied, so keep the status and fail without the local fallback.
            raise ServiceError(
                f"service returned HTTP {exc.code}; reading the error body failed",
                status=exc.code,
            ) from read_exc
        code = None
        message = f"service returned HTTP {exc.code}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            data = None
        if isinstance(data, dict):
            error = data.get("error")
            if isinstance(error, dict):
                code = str(error.get("code") or "") or None
                message = str(error.get("message") or message)
        raise ServiceError(message, status=exc.code, code=code) from exc
    except IncompleteRead as exc:
        # The status line arrived but the body was cut off. The request may
        # have been applied, so this must not trigger the local fallback.
        raise ServiceError("service response was truncated") from exc
    except URLError as exc:
        if _connection_refused(exc.reason):
            raise ServiceUnavailable(f"service is not running at {base_url}") from exc
        raise ServiceError(f"service request failed: {exc.reason}") from exc
    except TimeoutError as exc:
        raise ServiceError("service request timed out") from exc
    except OSError as exc:
        if _connection_refused(exc):
            raise ServiceUnavailable(f"service is not running at {base_url}") from exc
        raise ServiceError(f"service request failed: {exc}") from exc

    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ServiceError("service returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise ServiceError("service returned an unexpected JSON value")
    return data


def send_message(
    base_url: str,
    *,
    sender: str,
    recipient: str,
    message: str,
    message_id: str,
) -> dict[str, Any]:
    return request_json(
        base_url,
        "POST",
        "/messages",
        payload={
            "sender": sender,
            "recipient": recipient,
            "message": message,
            "message_id": message_id,
        },
    )


def pending_messages(base_url: str, *, agent: str, peek: bool) -> dict[str, Any]:
    if peek:
        return request_json(
            base_url,
            "GET",
            "/messages/pending",
            query={"agent": agent},
        )
    return request_json(
        base_url,
        "POST",
        "/messages/pending",
        payload={"agent": agent},
    )


def acknowledge(base_url: str, *, agent: str, message_id: str) -> dict[str, Any]:
    return request_json(
        base_url,
        "POST",
        f"/messages/{message_id}/ack",
        payload={"agent": agent},
    )


def history(base_url: str, *, limit: int | None = None) -> dict[str, Any]:
    query = {"limit": str(limit)} if limit is not None else None
    return request_json(base_url, "GET", "/messages/history", query=query)
