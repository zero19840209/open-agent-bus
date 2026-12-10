from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


@dataclass(frozen=True)
class Message:
    message_id: str
    sender: str
    recipient: str
    message: str
    created_at: str
    delivered: bool = False
    acknowledged: bool = False

    @classmethod
    def create(
        cls,
        *,
        sender: str,
        recipient: str,
        message: str,
        message_id: str | None = None,
    ) -> "Message":
        return cls(
            message_id=message_id or f"msg_{uuid4().hex[:16]}",
            sender=sender,
            recipient=recipient,
            message=message,
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Message":
        return cls(
            message_id=str(data["message_id"]),
            sender=str(data["sender"]),
            recipient=str(data["recipient"]),
            message=str(data["message"]),
            created_at=str(data["created_at"]),
            delivered=bool(data.get("delivered", False)),
            acknowledged=bool(data.get("acknowledged", False)),
        )

