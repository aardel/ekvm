"""Samsung Tizen WebSocket monitor input switching."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from ekvm.config import ConfigError, KeyStep


DEFAULT_KEY_DELAY_MS = 250


@dataclass(frozen=True)
class SamsungTizenConfig:
    host: str
    port: int = 8002
    token_file: Path | None = None
    app_name: str = "eKVM"
    default_delay_ms: int = DEFAULT_KEY_DELAY_MS

    @classmethod
    def from_dict(cls, raw: dict[str, object]) -> "SamsungTizenConfig":
        host = raw.get("host")
        if not isinstance(host, str) or not host:
            raise ConfigError("Samsung Tizen backend requires backendConfig.host")

        token_file = raw.get("tokenFile")

        return cls(
            host=host,
            port=int(raw.get("port", 8002)),
            token_file=Path(token_file).expanduser() if token_file else None,
            app_name=str(raw.get("appName", "eKVM")),
            default_delay_ms=int(raw.get("defaultDelayMs", DEFAULT_KEY_DELAY_MS)),
        )


class SamsungTizenBackend:
    """Sends configured key sequences to a Samsung Tizen display."""

    def __init__(self, config: SamsungTizenConfig) -> None:
        self.config = config

    def send_key(self, key: str) -> None:
        self.send_sequence([KeyStep(key=key)])

    def send_sequence(self, sequence: Iterable[KeyStep]) -> None:
        tv = self._connect()
        try:
            for step in sequence:
                delay_ms = step.delay_ms or self.config.default_delay_ms
                for _ in range(step.times):
                    tv.send_key(step.key)
                    time.sleep(delay_ms / 1000)
        finally:
            close = getattr(tv, "close", None)
            if close:
                close()

    def probe_connection(self) -> None:
        """Open a WebSocket to the TV and close it (no keys sent)."""

        tv = self._connect()
        try:
            return
        finally:
            close = getattr(tv, "close", None)
            if close:
                close()

    def _connect(self):
        try:
            from samsungtvws import SamsungTVWS
        except ImportError as exc:
            raise RuntimeError(
                "Missing dependency 'samsungtvws'. Install with: pip install -e ."
            ) from exc

        kwargs = {
            "host": self.config.host,
            "port": self.config.port,
            "name": self.config.app_name,
        }
        if self.config.token_file is not None:
            self.config.token_file.parent.mkdir(parents=True, exist_ok=True)
            kwargs["token_file"] = str(self.config.token_file)

        return SamsungTVWS(**kwargs)
