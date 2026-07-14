from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from open_agent_bus.models import Message


class JsonlBusStore:
    def __init__(self, data_dir: Path | str):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.history_path = self.data_dir / "history.jsonl"

    def send(self, *, sender: str, recipient: str, message: str) -> Message:
        item = Message.create(sender=sender, recipient=recipient, message=message)
        self._append(item)
        return item

    def pending(self, agent: str) -> list[Message]:
        return [
            item
            for item in self._read_all()
            if item.recipient == agent and not item.acknowledged
        ]

    def history(self) -> list[Message]:
        return self._read_all()

    def ack(self, agent: str, message_id: str) -> bool:
        messages = self._read_all()
        changed = False
        updated: list[Message] = []

        for item in messages:
            if item.recipient == agent and item.message_id == message_id and not item.acknowledged:
                updated.append(replace(item, delivered=True, acknowledged=True))
                changed = True
            else:
                updated.append(item)

        if changed:
            self._write_all(updated)
        return changed

    def _append(self, item: Message) -> None:
        with self.history_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(item.to_dict(), ensure_ascii=False) + "\n")

    def _read_all(self) -> list[Message]:
        if not self.history_path.exists():
            return []

        messages: list[Message] = []
        for line in self.history_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                messages.append(Message.from_dict(json.loads(line)))
        return messages

    def _write_all(self, messages: list[Message]) -> None:
        text = "".join(
            json.dumps(item.to_dict(), ensure_ascii=False) + "\n"
            for item in messages
        )
        self.history_path.write_text(text, encoding="utf-8")

