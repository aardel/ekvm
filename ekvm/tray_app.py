"""System tray UI for eKVM (optional dependency: pip install -e '.[tray]')."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from ekvm.config import (
    DEFAULT_CONFIG_PATH,
    ConfigError,
    load_topology,
    resolve_topology_config_path,
)

_LOG = logging.getLogger("ekvm.tray")


def _setup_logging() -> Path:
    log_path = Path.home() / ".config" / "ekvm" / "tray.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=logging.INFO,
            filename=str(log_path),
            format="%(asctime)s %(levelname)s %(message)s",
        )
    return log_path


def _run_cli(config_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    cmd = [
        sys.executable,
        "-m",
        "ekvm.cli",
        "--config",
        str(config_path.resolve()),
        *args,
    ]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _spawn_cli(config_path: Path, *args: str) -> None:
    def job() -> None:
        try:
            result = _run_cli(config_path, *args)
            _LOG.info("exit=%s cmd=%s", result.returncode, args)
            if result.stdout:
                _LOG.info("stdout: %s", result.stdout.rstrip())
            if result.stderr:
                _LOG.warning("stderr: %s", result.stderr.rstrip())
        except subprocess.TimeoutExpired:
            _LOG.error("timeout running %s", args)
        except OSError as exc:
            _LOG.error("failed to spawn ekvm: %s", exc)

    threading.Thread(target=job, name="ekvm-tray-action", daemon=True).start()


def _tray_icon_image():
    from PIL import Image, ImageDraw

    size = 64
    image = Image.new("RGB", (size, size), "#16162a")
    draw = ImageDraw.Draw(image)
    margin = 10
    draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin],
        radius=8,
        outline="#c8c8dc",
        width=3,
    )
    draw.line([22, 22, 42, 42], fill="#7c7c9c", width=3)
    draw.line([42, 22, 22, 42], fill="#7c7c9c", width=3)
    return image


def _print_tray_config_hint() -> None:
    print(
        "\n"
        "Pass your topology JSON with --config (full path is always safe).\n"
        "If you installed with `pip install -e .` from the eKVM repo, a relative path\n"
        "like `examples/...` is also resolved against that repo when it is not in the\n"
        "current folder. For example:\n"
        "  ekvm-tray --config examples/samsung-m7-two-computers.json\n"
        "\n"
        "Same as the main CLI:\n"
        "  ekvm --config examples/samsung-m7-two-computers.json tray\n"
        "\n"
        f"When --config is omitted, the default path is:\n  {DEFAULT_CONFIG_PATH}\n"
        "Create that file or copy an example there if you want a fixed location.\n",
        file=sys.stderr,
    )


def run_tray(config_path: Path) -> int:
    try:
        import pystray
        from pystray import Menu, MenuItem
    except ImportError:
        print(
            "Tray support needs optional packages. Install with:\n"
            '  pip install -e ".[tray]"',
            file=sys.stderr,
        )
        return 1

    log_path = _setup_logging()
    _LOG.info("starting tray for config=%s", config_path)

    try:
        topology = load_topology(config_path)
    except ConfigError as exc:
        _LOG.error("config error: %s", exc)
        print(f"Config error: {exc}", file=sys.stderr)
        if "not found" in str(exc).lower():
            _print_tray_config_hint()
        print(f"Details also written to {log_path}", file=sys.stderr)
        return 2

    candidates = topology.computers_with_monitor_inputs()

    def on_toggle(_icon, _item) -> None:
        _spawn_cli(config_path, "toggle")

    def on_status(_icon, _item) -> None:
        _spawn_cli(config_path, "status")

    def make_switch_handler(computer_id: str):
        def handler(_icon, _item) -> None:
            _spawn_cli(config_path, "switch", computer_id)

        return handler

    switch_items = [
        MenuItem(
            f"Switch to {topology.computers[cid].name} ({cid})",
            make_switch_handler(cid),
        )
        for cid in candidates
    ]

    menu_parts: list[Any] = [
        MenuItem("Toggle", on_toggle, enabled=len(candidates) >= 2),
    ]
    if switch_items:
        menu_parts.append(Menu.SEPARATOR)
        menu_parts.extend(switch_items)
    menu_parts.extend(
        [
            Menu.SEPARATOR,
            MenuItem("Status (see tray.log)", on_status),
            Menu.SEPARATOR,
            MenuItem("Quit", lambda icon, _item: icon.stop()),
        ]
    )
    menu = Menu(*menu_parts)

    icon = pystray.Icon(
        "ekvm",
        _tray_icon_image(),
        "eKVM",
        menu,
    )
    icon.run()
    return 0


def main() -> int:
    """Entry point when launched as ``python -m ekvm.tray_app`` (expects --config)."""
    import argparse

    parser = argparse.ArgumentParser(description="eKVM system tray")
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="Topology config path",
    )
    args = parser.parse_args()
    return run_tray(resolve_topology_config_path(args.config))


if __name__ == "__main__":
    raise SystemExit(main())
