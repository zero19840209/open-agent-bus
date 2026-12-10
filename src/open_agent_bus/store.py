from __future__ import annotations

import json
import os
import re
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from open_agent_bus.locking import exclusive_lock
from open_agent_bus.models import Message


MESSAGE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
MAX_ID_LENGTH = 128
MAX_MESSAGE_LENGTH = 65536


class MessageConflictError(ValueError):
    """Raised when a message id is reused with different content."""


def _clean_id(value: str, field_name: str) -> str:
    text = str(value).strip()
    if not text:
        raise ValueError(f"{field_name} is required")
    if len(text) > MAX_ID_LENGTH:
        raise ValueError(f"{field_name} is too long")
    if any(char.isspace() for char in text):
        raise ValueError(f"{field_name} cannot contain whitespace")
    return text


def _clean_message(value: str) -> str:
    text = str(value)
    if not text:
        raise ValueError("message is required")
    if len(text) > MAX_MESSAGE_LENGTH:
        raise ValueError("message is too long")
    return text


def _clean_message_id(value: str) -> str:
    text = str(value).strip()
    if not MESSAGE_ID_PATTERN.fullmatch(text):
        raise ValueError("message_id must match [A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
    return text


class JsonlBusStore:
    def __init__(self, data_dir: Path | str):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.history_path = self.data_dir / "history.jsonl"
        self.lock_path = self.data_dir / "history.jsonl.lock"

    def send(
        self,
        *,
        sender: str,
        recipient: str,
        message: str,
        message_id: str | None = None,
    ) -> Message:
        item, _created = self.send_message(
            sender=sender,
            recipient=recipient,
            message=message,
            message_id=message_id,
        )
        return item

    def send_message(
        self,
        *,
        sender: str,
        recipient: str,
        message: str,
        message_id: str | None = None,
    ) -> tuple[Message, bool]:
        clean_sender = _clean_id(sender, "sender")
        clean_recipient = _clean_id(recipient, "recipient")
        clean_message = _clean_message(message)
        clean_message_id = _clean_message_id(message_id) if message_id else None

        with exclusive_lock(self.lock_path):
            messages = self._read_all()
            if clean_message_id:
                for item in messages:
                    if item.message_id != clean_message_id:
                        continue
                    if (
                        item.sender == clean_sender
                        and item.recipient == clean_recipient
                        and item.message == clean_message
                    ):
                        return item, False
                    raise MessageConflictError(
                        f"message_id {clean_message_id} already exists with different content"
                    )

            item = Message.create(
                sender=clean_sender,
                recipient=clean_recipient,
                message=clean_message,
                message_id=clean_message_id,
            )
            self._append(item)
            return item, True

    def pending(self, agent: str, *, peek: bool = False) -> list[Message]:
        clean_agent = _clean_id(agent, "agent")
        with exclusive_lock(self.lock_path):
            messages = self._read_all()
            pending = [
                item
                for item in messages
                if item.recipient == clean_agent and not item.acknowledged
            ]
            if peek or not pending:
                return pending

            changed = False
            updated: list[Message] = []
            pending_ids = {item.message_id for item in pending if not item.delivered}
            for item in messages:
                if item.message_id in pending_ids:
                    updated.append(replace(item, delivered=True))
                    changed = True
                else:
                    updated.append(item)
            if changed:
                self._write_all(updated)
            return [
                item
                for item in updated
                if item.recipient == clean_agent and not item.acknowledged
            ]

    def history(self, limit: int | None = None) -> list[Message]:
        with exclusive_lock(self.lock_path):
            messages = self._read_all()
        if limit is not None:
            return messages[-limit:]
        return messages

    def get(self, message_id: str) -> Message | None:
        clean_message_id = _clean_message_id(message_id)
        with exclusive_lock(self.lock_path):
            for item in self._read_all():
                if item.message_id == clean_message_id:
                    return item
        return None

    def ack(self, agent: str, message_id: str) -> bool:
        clean_agent = _clean_id(agent, "agent")
        clean_message_id = _clean_message_id(message_id)
        with exclusive_lock(self.lock_path):
            messages = self._read_all()
            changed = False
            updated: list[Message] = []

            for item in messages:
                if (
                    item.recipient == clean_agent
                    and item.message_id == clean_message_id
                    and not item.acknowledged
                ):
                    updated.append(replace(item, delivered=True, acknowledged=True))
                    changed = True
                else:
                    updated.append(item)

            if changed:
                self._write_all(updated)
            return changed

    def counts(self) -> dict[str, int]:
        with exclusive_lock(self.lock_path):
            messages = self._read_all()
        return {
            "messages": len(messages),
            "pending": sum(1 for item in messages if not item.acknowledged),
        }

    def _append(self, item: Message) -> None:
        with self.history_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(item.to_dict(), ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    def _read_all(self) -> list[Message]:
        if not self.history_path.exists():
            return []

        # Split on "\n" only: str.splitlines() also breaks on U+2028, U+2029 and
        # U+0085, which are valid unescaped characters inside a JSON string and
        # would turn one record into uninspectable fragments.
        lines = self.history_path.read_text(encoding="utf-8").split("\n")
        if lines and lines[-1] == "":
            lines.pop()

        messages: list[Message] = []
        dropped_torn_tail = False
        for index, line in enumerate(lines):
            if not line.strip():
                continue
            try:
                messages.append(Message.from_dict(json.loads(line)))
            except (json.JSONDecodeError, KeyError, TypeError):
                if index == len(lines) - 1:
                    # A crash mid-append leaves a torn final line. Drop it
                    # instead of failing every later read, and rewrite the file
                    # so the next append cannot run into the torn bytes.
                    dropped_torn_tail = True
                    continue
                raise
        if dropped_torn_tail:
            self._write_all(messages)
        return messages

    def _write_all(self, messages: list[Message]) -> None:
        text = "".join(
            json.dumps(item.to_dict(), ensure_ascii=False) + "\n"
            for item in messages
        )
        temp_path = self.data_dir / f".history.{os.getpid()}.{uuid4().hex}.tmp"
        try:
            with temp_path.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(temp_path, self.history_path)
        finally:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass
