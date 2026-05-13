"""Interactive Samsung input sequence calibration (Phase 1 roadmap)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ekvm.backends.samsung_tizen import SamsungTizenBackend, SamsungTizenConfig
from ekvm.config import (
    ConfigError,
    KeyStep,
    Monitor,
    Topology,
    key_step_to_raw,
    load_topology_document,
    parse_topology,
    save_topology_document,
    set_monitor_input_sequence,
)


_KEY_SHORTCUTS: dict[str, str] = {
    "source": "KEY_SOURCE",
    "up": "KEY_UP",
    "down": "KEY_DOWN",
    "left": "KEY_LEFT",
    "right": "KEY_RIGHT",
    "enter": "KEY_ENTER",
}


def _backend_for(monitor: Monitor) -> SamsungTizenBackend:
    if monitor.backend != "samsung-tizen":
        raise ConfigError(
            f"Interactive calibrate requires backend samsung-tizen (got {monitor.backend!r}). "
            "For ddc-ci, set inputSource in JSON; use `ekvm sequence-preview` to review."
        )
    return SamsungTizenBackend(SamsungTizenConfig.from_dict(monitor.backend_config))


def format_sequence_preview(topology: Topology, monitor_id: str, computer_id: str) -> str:
    try:
        monitor = topology.monitors[monitor_id]
    except KeyError as exc:
        raise ConfigError(f"Unknown monitor id: {monitor_id}") from exc

    topology.computer(computer_id)
    try:
        monitor_input = monitor.inputs[computer_id]
    except KeyError as exc:
        raise ConfigError(
            f"Monitor {monitor_id} has no input mapping for computer {computer_id}"
        ) from exc

    lines: list[str] = []
    lines.append(
        f"Monitor {monitor.name} ({monitor.id}) -> "
        f"{topology.computers[computer_id].name} ({computer_id})"
    )
    lines.append(f"Label: {monitor_input.label}")
    lines.append("")

    if monitor.backend == "ddc-ci":
        lines.append("DDC/CI (Windows/Linux via monitorcontrol):")
        if monitor_input.ddc_input_source:
            lines.append(f"  inputSource: {monitor_input.ddc_input_source!r}")
        else:
            lines.append("  (no inputSource)")
        lines.append("")
        lines.append("No Tizen key sequence for this backend.")
        return "\n".join(lines)

    lines.append("Expanded key sends (order matches runtime):")
    n = 1
    if not monitor_input.sequence:
        lines.append("  (no automated steps)")
    else:
        for step in monitor_input.sequence:
            delay_note = (
                f"  (pause {step.delay_ms} ms after each send)"
                if step.delay_ms is not None
                else ""
            )
            for _ in range(step.times):
                lines.append(f"  {n}. {step.key}{delay_note}")
                n += 1

    lines.append("")
    lines.append("Sequence JSON:")
    lines.append(
        json.dumps(
            [key_step_to_raw(s) for s in monitor_input.sequence],
            indent=2,
        )
    )
    return "\n".join(lines)


def run_calibrate(
    config_path: Path,
    monitor_id: str,
    computer_id: str,
    *,
    no_open: bool,
) -> int:
    document = load_topology_document(config_path)
    topology = parse_topology(document)

    try:
        monitor = topology.monitors[monitor_id]
    except KeyError as exc:
        raise ConfigError(f"Unknown monitor id: {monitor_id}") from exc

    topology.computer(computer_id)
    if computer_id not in monitor.inputs:
        raise ConfigError(
            f"Monitor {monitor_id} has no input mapping for computer {computer_id}."
        )

    backend = _backend_for(monitor)
    recorded: list[KeyStep] = []
    pending_delay_ms: int | None = None
    warned_left = False

    comp = topology.computers[computer_id]
    print(
        f"Calibrating {monitor.name} ({monitor.id}) -> {comp.name} ({computer_id})\n"
        f"Config file: {config_path}\n"
    )
    print(
        "Samsung source menu: never use KEY_LEFT from column 1 — it exposes Smart Hub.\n"
        "Type ? for commands.\n"
    )

    if not no_open:
        print("Opening source menu with KEY_SOURCE (delayMs=100 on that step)...")
        first = KeyStep(key="KEY_SOURCE", times=1, delay_ms=100)
        backend.send_sequence([first])
        recorded.append(first)

    while True:
        try:
            line = input("calibrate> ").strip()
        except EOFError:
            print("\nEOF — exiting without save.", file=sys.stderr)
            return 1

        if not line:
            continue

        parts = line.split()
        cmd = parts[0].lower()

        if cmd in ("?", "help", "h"):
            _print_help()
            continue

        if cmd in ("q", "quit", "exit"):
            print("Exiting without writing the config.")
            return 0

        if cmd == "preview":
            print(json.dumps([key_step_to_raw(s) for s in recorded], indent=2))
            continue

        if cmd == "undo":
            if not recorded:
                print("Nothing to undo.")
            else:
                removed = recorded.pop()
                print(f"Removed last step from buffer: {removed} (TV state unchanged.)")
            continue

        if cmd == "save":
            if not recorded:
                print("Recorded sequence is empty; refusing to save.")
                continue
            sequence_raw = [key_step_to_raw(s) for s in recorded]
            set_monitor_input_sequence(document, monitor_id, computer_id, sequence_raw)
            save_topology_document(config_path, document)
            print(f"Saved {len(recorded)} step(s) to {config_path}")
            return 0

        if cmd == "delay":
            if len(parts) != 2:
                print("Usage: delay <milliseconds>  (applies to the next key step only)")
                continue
            try:
                pending_delay_ms = int(parts[1])
            except ValueError:
                print("delay needs an integer millisecond value.")
                continue
            if pending_delay_ms < 0:
                print("delay must be non-negative.")
                pending_delay_ms = None
                continue
            print(f"Next key step will include delayMs={pending_delay_ms}.")
            continue

        tizen_key: str | None = None
        times = 1

        if cmd == "key":
            if len(parts) < 2:
                print("Usage: key KEY_NAME  (example: key KEY_UP)")
                continue
            tizen_key = parts[1]
            if len(parts) == 3:
                try:
                    times = int(parts[2])
                except ValueError:
                    print("Optional third argument must be repeat count (integer).")
                    continue
        elif cmd in _KEY_SHORTCUTS:
            tizen_key = _KEY_SHORTCUTS[cmd]
            if len(parts) == 2:
                try:
                    times = int(parts[1])
                except ValueError:
                    print("Optional repeat count must be an integer.")
                    continue
            elif len(parts) > 2:
                print("Too many arguments. Example: down 3")
                continue
        elif cmd.startswith("KEY_"):
            tizen_key = cmd
            if len(parts) == 2:
                try:
                    times = int(parts[1])
                except ValueError:
                    print("Optional repeat count must be an integer.")
                    continue
        else:
            print(f"Unknown command: {line!r}. Type ? for help.")
            continue

        if times < 1:
            print("Repeat count must be at least 1.")
            continue

        if tizen_key == "KEY_LEFT" and not warned_left:
            print(
                "Warning: KEY_LEFT in the Samsung source picker can expose Smart Hub "
                "from column 1."
            )
            warned_left = True

        step = KeyStep(key=tizen_key, times=times, delay_ms=pending_delay_ms)
        pending_delay_ms = None

        backend.send_sequence([step])
        recorded.append(step)
        print(f"Sent and recorded: {step}")

    return 0


def _print_help() -> None:
    print(
        "\n".join(
            [
                "Commands:",
                "  up|down|left|right|enter|source [N]   send Tizen key N times (default 1)",
                "  key KEY_NAME [N]                       send explicit key, optional repeat",
                "  KEY_NAME [N]                           same as key KEY_NAME",
                "  delay <ms>                             attach delayMs to the next step only",
                "  undo                                   remove last recorded step (does not unsend)",
                "  preview                                show JSON for the buffered sequence",
                "  save                                   write sequence into the config file",
                "  quit                                   exit without saving",
                "  ?|help                                 this text",
                "",
                "Tip: start from the monitor's current input, open the source menu, then",
                "navigate with UP/DOWN and confirm with ENTER.",
            ]
        )
    )
