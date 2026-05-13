"""Persist which computer eKVM last switched to (per topology file)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ekvm.config import ConfigError


def active_state_path(config_path: Path) -> Path:
    return config_path.parent / f"{config_path.name}.ekvm-active"


def read_active_computer_id(config_path: Path) -> str | None:
    path = active_state_path(config_path)
    if not path.exists():
        return None

    try:
        raw_text = path.read_text(encoding="utf-8")
        data: Any = json.loads(raw_text)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError(
            f"Active state file is unreadable or invalid JSON: {path}\n"
            f"Delete it or fix the contents. ({exc})"
        ) from exc

    if not isinstance(data, dict):
        raise ConfigError(f"Active state must be a JSON object: {path}")

    value = data.get("activeComputerId")
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ConfigError(f"activeComputerId must be a non-empty string in {path}")

    return value


def write_active_computer_id(config_path: Path, computer_id: str) -> None:
    path = active_state_path(config_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"activeComputerId": computer_id}
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
