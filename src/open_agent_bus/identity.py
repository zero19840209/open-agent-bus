from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


DEFAULT_CONFIG_PATH = Path(".open-agent-bus") / "config.json"


@dataclass(frozen=True)
class BusIdentity:
    bus_id: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BusIdentity":
        bus_id = str(data.get("bus_id", "")).strip()
        if not bus_id:
            raise ValueError("identity config is missing bus_id")
        return cls(bus_id=bus_id)


def normalize_bus_id(value: str) -> str:
    bus_id = value.strip()
    if not bus_id:
        raise ValueError("bus_id is required")
    if any(char.isspace() for char in bus_id):
        raise ValueError("bus_id cannot contain whitespace")
    return bus_id


def write_identity(config_path: Path | str, bus_id: str) -> BusIdentity:
    identity = BusIdentity(bus_id=normalize_bus_id(bus_id))
    path = Path(config_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(identity.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return identity


def read_identity(config_path: Path | str) -> BusIdentity | None:
    path = Path(config_path)
    if not path.exists():
        return None
    return BusIdentity.from_dict(json.loads(path.read_text(encoding="utf-8")))


def require_bus_id(config_path: Path | str, override: str | None = None) -> str:
    if override:
        return normalize_bus_id(override)

    identity = read_identity(config_path)
    if identity:
        return identity.bus_id

    raise ValueError(
        "bus_id is not configured; run `open-agent-bus init --id <bus_id>` "
        "or pass an explicit --from/--agent value"
    )
