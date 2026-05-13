"""DDC/CI monitor control via the optional ``monitorcontrol`` package (Windows/Linux)."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Any

from ekvm.config import ConfigError


@dataclass(frozen=True)
class DdcCiConfig:
    """Which physical display index ``get_monitors()`` uses (0-based)."""

    monitor_index: int = 0

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DdcCiConfig":
        return cls(monitor_index=int(raw.get("monitorIndex", 0)))


def _require_supported_platform() -> None:
    if sys.platform == "darwin":
        raise ConfigError(
            "ddc-ci in eKVM uses the monitorcontrol library, which supports Linux and "
            "Windows only. On macOS use backend \"manual\" or automate `ddcctl` outside "
            "eKVM until a native backend exists."
        )


def resolve_input_source(name: str) -> Any:
    """Map ``HDMI1``, ``dp1``, etc. to ``monitorcontrol.InputSource``."""

    try:
        from monitorcontrol import InputSource
    except ImportError as exc:
        raise ConfigError(
            "ddc-ci requires the monitorcontrol package. Install with: pip install -e \".[ddc]\""
        ) from exc

    key = "".join(ch for ch in name.strip() if ch.isalnum() or ch == "_").upper()
    if not key:
        raise ConfigError(f"Empty inputSource after normalizing {name!r}")

    if not hasattr(InputSource, key):
        choices = sorted(
            e.name for e in InputSource if e.name != "OFF"
        )
        raise ConfigError(
            f"Unknown DDC inputSource {name!r}. "
            f"Use an InputSource name such as: {', '.join(choices)}"
        )

    return getattr(InputSource, key)


class DdcCiBackend:
    """Sets the video input on a DDC/CI capable display."""

    def __init__(self, config: DdcCiConfig) -> None:
        self.config = config

    def set_input_source(self, source_name: str) -> None:
        _require_supported_platform()

        try:
            from monitorcontrol import get_monitors
        except ImportError as exc:
            raise ConfigError(
                "ddc-ci requires the monitorcontrol package. Install with: pip install -e \".[ddc]\""
            ) from exc

        source = resolve_input_source(source_name)
        monitors = list(get_monitors())
        idx = self.config.monitor_index
        if idx < 0 or idx >= len(monitors):
            raise ConfigError(
                f"DDC monitorIndex {idx} is out of range (found {len(monitors)} display(s))"
            )

        monitor = monitors[idx]
        try:
            with monitor:
                monitor.set_input_source(source)
        except OSError as exc:
            raise ConfigError(f"DDC/CI I/O failed for display index {idx}: {exc}") from exc
        except Exception as exc:
            raise ConfigError(
                f"DDC/CI could not set input to {source_name!r} on display {idx}: {exc}"
            ) from exc

    def probe(self) -> int:
        """Return how many displays ``monitorcontrol`` enumerates, or raise ConfigError."""

        _require_supported_platform()
        try:
            from monitorcontrol import get_monitors
        except ImportError as exc:
            raise ConfigError(
                "ddc-ci requires the monitorcontrol package. Install with: pip install -e \".[ddc]\""
            ) from exc

        return len(list(get_monitors()))
