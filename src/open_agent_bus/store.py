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
    if not text.strip():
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
            messages, torn_tail = self._load()
            if torn_tail:
                # Repair before appending so the new record cannot be glued to
                # the partial bytes of a crashed write.
                self._write_all(messages)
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
            messages, torn_tail = self._load()
            pending = [
                item
                for item in messages
                if item.recipient == clean_agent and not item.acknowledged
            ]
            if peek:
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
            if changed or torn_tail:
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
            messages, torn_tail = self._load()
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

            if changed or torn_tail:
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

    def _load(self) -> tuple[list[Message], bool]:
        """Return the messages and whether the file ends with an unterminated record.

        Records are split at the byte level on b"\n", so a tail cut inside a
        multi-byte UTF-8 character never raises: the complete records decode
        strictly, and only the final unterminated segment is attempted
        separately. That tail is a partially written record from a crashed
        append. A tail that still parses is included (the bytes were fully
        written); an unparseable tail is ignored. Reads never modify the file -
        persisting callers repair the torn tail under the lock.
        """
        if not self.history_path.exists():
            return [], False

        parts = self.history_path.read_bytes().split(b"\n")
        tail: bytes | None = None
        if parts and parts[-1] == b"":
            parts.pop()  # the trailing newline terminated the last record
        else:
            tail = parts.pop()

        messages = [self._parse_record(part) for part in parts if part.strip()]
        if tail is not None and tail.strip():
            try:
                messages.append(self._parse_record(tail))
            except ValueError:
                pass  # torn final record; drop it from this read
        return messages, tail is not None

    @staticmethod
    def _parse_record(raw: bytes) -> Message:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("history contains an unreadable record") from exc
        if not isinstance(data, dict):
            raise ValueError("history contains an unreadable record")
        try:
            return Message.from_dict(data)
        except (KeyError, TypeError) as exc:
            raise ValueError("history contains an unreadable record") from exc

    def _read_all(self) -> list[Message]:
        return self._load()[0]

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
