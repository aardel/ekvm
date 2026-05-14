"""Command line entry point for the eKVM prototype."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ekvm.active_state import (
    active_state_path,
    read_active_computer_id,
    write_active_computer_id,
)
from ekvm.backends.ddc_ci import DdcCiBackend, DdcCiConfig
from ekvm.backends.samsung_tizen import SamsungTizenBackend, SamsungTizenConfig
from ekvm.calibrate import format_sequence_preview, run_calibrate
from ekvm.config import (
    DEFAULT_CONFIG_PATH,
    ConfigError,
    Monitor,
    key_step_to_raw,
    load_topology,
    resolve_topology_config_path,
)
from ekvm.input_agent_client import (
    probe_input_agent_target,
    run_input_agent_notify_after_monitors,
)
from ekvm.director import check_director_ready, run_director
from ekvm.input_handoff import run_input_handoff_after_monitors
from ekvm.tray_app import run_tray


KNOWN_MONITOR_BACKENDS = frozenset({"samsung-tizen", "manual", "ddc-ci"})
AUTOMATED_MONITOR_BACKENDS = frozenset({"samsung-tizen"})


def _print_cli_needs_command() -> None:
    print(
        "ekvm needs a command. Examples (paths work from any folder if you installed\n"
        "from the eKVM repo with `pip install -e .`; relative paths fall back to that repo):\n"
        "  ekvm --config examples/samsung-m7-two-computers.json validate\n"
        "  ekvm --config examples/samsung-m7-two-computers.json doctor\n"
        "  ekvm --config examples/samsung-m7-two-computers.json status\n"
        "  ekvm --config examples/samsung-m7-two-computers.json whoami\n"
        "  ekvm --config examples/samsung-m7-two-computers.json tray\n"
        '  ekvm --config examples/two-computers-input-agent-stub.json director --to pc\n'
        "\n"
        f"If you omit --config, the default is:\n  {DEFAULT_CONFIG_PATH}\n"
        "\nRun  ekvm -h  for full help.\n",
        file=sys.stderr,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ekvm",
        description="Prototype local KVM coordinator.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help=f"Topology config path. Default: {DEFAULT_CONFIG_PATH}",
    )

    subcommands = parser.add_subparsers(dest="command", required=False)

    subcommands.add_parser("validate", help="Validate the topology config.")

    subcommands.add_parser(
        "doctor",
        help=(
            "Probe samsung-tizen (WebSocket) and ddc-ci (monitorcontrol); skip manual."
        ),
    )

    switch_parser = subcommands.add_parser(
        "switch",
        help=(
            "Walk every monitor in the topology: automated backends switch; "
            "manual monitors print a reminder only."
        ),
    )
    switch_parser.add_argument("computer_id", help="Target computer id.")
    switch_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print plan only; no TV keys, DDC writes, or active-state file update.",
    )

    toggle_parser = subcommands.add_parser(
        "toggle",
        help=(
            "Switch to the next computer in sorted order among those with monitor "
            "mappings (binary desk: flips). See also `status`."
        ),
    )
    toggle_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print plan only; no TV keys, DDC writes, or active-state file update.",
    )

    status_parser = subcommands.add_parser(
        "status",
        help="Show stored active computer and toggle candidates for this config.",
    )

    subcommands.add_parser(
        "whoami",
        help="Show topology path, OS host name, optional localComputerId, switch state.",
    )

    send_key_parser = subcommands.add_parser(
        "send-key",
        help="Send one Samsung Tizen key to one monitor.",
    )
    send_key_parser.add_argument("monitor_id", help="Monitor id.")
    send_key_parser.add_argument("key", help="Tizen key name, for example KEY_SOURCE.")

    calibrate_parser = subcommands.add_parser(
        "calibrate",
        help="Interactively record a Samsung input sequence into the config file.",
    )
    calibrate_parser.add_argument("monitor_id", help="Monitor id.")
    calibrate_parser.add_argument("computer_id", help="Target computer id.")
    calibrate_parser.add_argument(
        "--no-open",
        action="store_true",
        help="Do not send KEY_SOURCE at the start (you open the menu yourself).",
    )

    preview_parser = subcommands.add_parser(
        "sequence-preview",
        help="Print how a configured monitor input sequence expands at runtime.",
    )
    preview_parser.add_argument("monitor_id", help="Monitor id.")
    preview_parser.add_argument("computer_id", help="Computer id.")

    subcommands.add_parser(
        "tray",
        help="System tray menu (install extras: pip install -e \".[tray]\").",
    )

    director_parser = subcommands.add_parser(
        "director",
        help=(
            "Forward this machine's keyboard/mouse to a peer's ekvm-input-agent "
            '(install: pip install -e ".[director]"). Any OS that supports pynput.'
        ),
    )
    director_parser.add_argument(
        "--to",
        dest="target_computer",
        required=True,
        metavar="COMPUTER_ID",
        help="Topology computer id to forward to (must have inputAgent.targets entry).",
    )
    director_parser.add_argument(
        "--grab",
        action="store_true",
        help="Try to suppress local delivery (OS-specific; may need elevated rights).",
    )
    director_parser.add_argument(
        "--stop-key",
        default="f12",
        metavar="NAME",
        help="Key to exit the director (default: f12). Examples: escape, f1.",
    )
    director_parser.add_argument(
        "--check",
        action="store_true",
        help=(
            "Verify topology, target, and input-agent handshake, then exit "
            "without capturing keyboard/mouse."
        ),
    )
    director_parser.add_argument(
        "--reconnect-attempts",
        type=int,
        default=3,
        help=(
            "How many times director should try to reconnect after a peer send "
            "failure before exiting (default: 3; use 0 to disable)."
        ),
    )
    director_parser.add_argument(
        "--reconnect-delay",
        type=float,
        default=1.0,
        metavar="SECONDS",
        help="Seconds to wait between director reconnect attempts (default: 1.0).",
    )

    args = parser.parse_args(argv)

    if not args.command:
        _print_cli_needs_command()
        return 2

    args.config = resolve_topology_config_path(args.config)

    try:
        if args.command == "validate":
            return _validate(args.config)
        if args.command == "doctor":
            return _doctor(args.config)
        if args.command == "switch":
            return _switch(args.config, args.computer_id, dry_run=args.dry_run)
        if args.command == "toggle":
            return _toggle(args.config, dry_run=args.dry_run)
        if args.command == "status":
            return _status(args.config)
        if args.command == "whoami":
            return _whoami(args.config)
        if args.command == "send-key":
            return _send_key(args.config, args.monitor_id, args.key)
        if args.command == "calibrate":
            return run_calibrate(
                args.config,
                args.monitor_id,
                args.computer_id,
                no_open=args.no_open,
            )
        if args.command == "sequence-preview":
            return _sequence_preview(args.config, args.monitor_id, args.computer_id)
        if args.command == "tray":
            return run_tray(args.config)
        if args.command == "director":
            if args.check:
                return check_director_ready(
                    args.config,
                    target_computer_id=args.target_computer,
                )
            return run_director(
                args.config,
                target_computer_id=args.target_computer,
                grab=args.grab,
                stop_key_name=args.stop_key,
                reconnect_attempts=args.reconnect_attempts,
                reconnect_delay_seconds=args.reconnect_delay,
            )
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130

    parser.error(f"Unknown command: {args.command}")
    return 2


def _validate(config_path: Path) -> int:
    topology = load_topology(config_path)

    unknown = [
        monitor
        for monitor in topology.monitors.values()
        if monitor.backend not in KNOWN_MONITOR_BACKENDS
    ]
    if unknown:
        names = ", ".join(f"{monitor.id}:{monitor.backend}" for monitor in unknown)
        raise ConfigError(f"Unknown monitor backends: {names}")

    if sys.platform == "darwin":
        ddc_monitors = [m for m in topology.monitors.values() if m.backend == "ddc-ci"]
        if ddc_monitors:
            ids = ", ".join(m.id for m in ddc_monitors)
            print(
                f"Note: ddc-ci monitors ({ids}) are not supported on macOS with the "
                "current driver (monitorcontrol is Windows/Linux only)."
            )

    print(
        "Config OK: "
        f"{len(topology.computers)} computers, "
        f"{len(topology.monitors)} monitors, "
        f"{len(topology.input_devices)} input devices"
    )
    if topology.local_computer_id:
        loc = topology.computer(topology.local_computer_id)
        print(f"Local computer: {loc.id} ({loc.name})")
    if topology.input_handoff:
        h = topology.input_handoff
        n = len(h.commands)
        print(
            f"inputHandoff: {n} command mapping(s), "
            f"timeoutSeconds={h.timeout_seconds}"
        )
    if topology.input_agent:
        ia = topology.input_agent
        ids = ", ".join(sorted(ia.targets))
        print(
            f"inputAgent: target(s) for computer id(s): {ids}, "
            f"timeoutSeconds={ia.timeout_seconds}"
        )
    return 0


def _doctor(config_path: Path) -> int:
    topology = load_topology(config_path)
    print(f"Doctor (topology: {config_path})")

    failures = 0
    for monitor in topology.monitors.values():
        if monitor.backend == "manual":
            print(f"- {monitor.name} ({monitor.id}): manual - skipped")
            continue
        if monitor.backend == "ddc-ci":
            cfg = DdcCiConfig.from_dict(monitor.backend_config)
            print(
                f"- {monitor.name} ({monitor.id}): ddc-ci (monitorIndex={cfg.monitor_index}) ... ",
                end="",
                flush=True,
            )
            try:
                count = DdcCiBackend(cfg).probe()
            except ConfigError as exc:
                print(f"not available ({exc})")
                failures += 1
            else:
                print(
                    f"OK - monitorcontrol sees {count} physical display(s) on this host; "
                    f"this monitor entry uses monitorIndex={cfg.monitor_index}"
                )
            continue

        if monitor.backend != "samsung-tizen":
            print(f"- {monitor.name} ({monitor.id}): skipped (backend {monitor.backend!r})")
            continue

        cfg = SamsungTizenConfig.from_dict(monitor.backend_config)
        token = cfg.token_file
        token_note = ""
        if token is not None:
            token_note = f", token file {'exists' if token.is_file() else 'missing'}: {token}"

        print(
            f"- {monitor.name} ({monitor.id}): {cfg.host}:{cfg.port}{token_note} ... ",
            end="",
            flush=True,
        )
        try:
            SamsungTizenBackend(cfg).probe_connection()
        except (RuntimeError, OSError, ConnectionError, TimeoutError) as exc:
            print(f"FAIL ({exc})")
            failures += 1
        except Exception as exc:
            print(f"FAIL ({type(exc).__name__}: {exc})")
            failures += 1
        else:
            print("OK")

    if topology.input_agent:
        probe_timeout = min(5.0, topology.input_agent.timeout_seconds)
        for cid in sorted(topology.input_agent.targets):
            target = topology.input_agent.targets[cid]
            tls_note = "tls" if target.use_tls else "tcp"
            auth_note = "token" if target.token else "anonymous"
            print(
                f"- inputAgent {cid!r} -> {target.host}:{target.port} "
                f"({tls_note}, {auth_note}, peer={target.peer_id!r}) ... ",
                end="",
                flush=True,
            )
            try:
                probe_input_agent_target(target, timeout_seconds=probe_timeout)
            except (TimeoutError, OSError) as exc:
                print(f"FAIL ({exc})")
                failures += 1
            except Exception as exc:
                print(f"FAIL ({type(exc).__name__}: {exc})")
                failures += 1
            else:
                print("OK")

    return 1 if failures else 0


def _switch(config_path: Path, computer_id: str, *, dry_run: bool = False) -> int:
    topology = load_topology(config_path)
    computer = topology.computer(computer_id)

    if not any(computer_id in m.inputs for m in topology.monitors.values()):
        raise ConfigError(f"No monitor input mappings found for {computer_id}")

    prefix = "DRY RUN: " if dry_run else ""
    print(f"{prefix}Switching monitors to {computer.name} ({computer.id})")
    automated = 0
    for monitor in topology.monitors.values():
        if computer_id not in monitor.inputs:
            print(
                f"- {monitor.name} ({monitor.id}): skipped "
                f"(no input mapping for {computer_id})"
            )
            continue

        monitor_input = monitor.inputs[computer_id]

        if monitor.backend == "manual":
            print(
                f"- {monitor.name} ({monitor.id}): manual - "
                f"select {monitor_input.label!r} yourself"
            )
            continue

        if monitor.backend == "ddc-ci":
            cfg = DdcCiConfig.from_dict(monitor.backend_config)
            src = monitor_input.ddc_input_source
            if not src:
                raise ConfigError(
                    f"Monitor {monitor.id} ddc-ci mapping for {computer_id} has no inputSource"
                )
            print(
                f"- {monitor.name} ({monitor.id}): {monitor_input.label} "
                f"(DDC input {src!r}, monitorIndex={cfg.monitor_index})"
            )
            if dry_run:
                print(
                    f"  (would set input via monitorcontrol to {src!r} "
                    f"on display index {cfg.monitor_index})"
                )
            else:
                DdcCiBackend(cfg).set_input_source(src)
            automated += 1
            continue

        if monitor.backend == "samsung-tizen":
            print(f"- {monitor.name} ({monitor.id}): {monitor_input.label}")
            if dry_run:
                raw_seq = [key_step_to_raw(s) for s in monitor_input.sequence]
                print(f"  (would send {len(raw_seq)} key step(s): {json.dumps(raw_seq)})")
            else:
                _backend_for(monitor).send_sequence(monitor_input.sequence)
            automated += 1
            continue

        raise ConfigError(f"Unhandled monitor backend: {monitor.backend!r}")

    if automated == 0:
        print(
            "No automated monitor switches ran "
            "(only manual monitors, or no automated monitor mappings for this computer)."
        )

    agent_rc = run_input_agent_notify_after_monitors(
        topology, computer_id, dry_run=dry_run
    )
    if agent_rc != 0:
        print(
            "Monitors were switched, but input agent notification failed; "
            "active state file was not updated.",
            file=sys.stderr,
        )
        return agent_rc

    handoff_rc = run_input_handoff_after_monitors(
        topology, computer_id, dry_run=dry_run
    )
    if handoff_rc != 0:
        print(
            "Monitors were switched, but input handoff failed; "
            "active state file was not updated.",
            file=sys.stderr,
        )
        return handoff_rc

    if dry_run:
        print(
            "Dry run: no TV keys, DDC writes, input agent connections, "
            "or input handoff subprocesses; active state file not updated."
        )
    else:
        write_active_computer_id(config_path, computer_id)
    return 0


def _next_toggle_target(candidates: tuple[str, ...], stored: str | None) -> str:
    if len(candidates) < 2:
        raise ConfigError(
            "toggle needs at least two computers that have monitor input mappings"
        )

    if stored in candidates:
        index = candidates.index(stored)
        return candidates[(index + 1) % len(candidates)]

    if len(candidates) == 2:
        print(
            "No (or stale) active state; assuming first toggle should hit the "
            f"second id in sorted order: {candidates[1]!r}. "
            "Run `switch <id>` once to align state if that is wrong."
        )
        return candidates[1]

    raise ConfigError(
        "Set the active computer first, then use toggle. Example: "
        f"ekvm switch {candidates[0]}"
    )


def _toggle(config_path: Path, *, dry_run: bool = False) -> int:
    topology = load_topology(config_path)
    candidates = topology.computers_with_monitor_inputs()
    stored = read_active_computer_id(config_path)
    target = _next_toggle_target(candidates, stored)
    return _switch(config_path, target, dry_run=dry_run)


def _status(config_path: Path) -> int:
    topology = load_topology(config_path)
    candidates = topology.computers_with_monitor_inputs()
    stored = read_active_computer_id(config_path)
    path = active_state_path(config_path)

    print(f"Topology: {config_path}")
    print(f"Active state file: {path}")
    if stored is None:
        print("Stored active computer: (none)")
    elif stored in candidates:
        print(f"Stored active computer: {stored} ({topology.computers[stored].name})")
    else:
        print(
            f"Stored active computer: {stored!r} "
            f"(not in toggle set {list(candidates)} - stale)"
        )

    print("Computers with monitor input mappings (toggle order when 2+):")
    if not candidates:
        print("  (none)")
    else:
        for cid in candidates:
            print(f"  - {cid}: {topology.computers[cid].name}")

    if len(candidates) < 2:
        print(
            "\nNote: `toggle` needs at least two computers listed on monitor inputs."
        )
    return 0


def _whoami(config_path: Path) -> int:
    import socket

    topology = load_topology(config_path)
    print(f"Topology file: {config_path}")
    print(f"OS host name: {socket.gethostname()}")
    if topology.local_computer_id:
        loc = topology.computer(topology.local_computer_id)
        print(f"localComputerId: {loc.id} ({loc.name}, os={loc.os})")
    else:
        print("localComputerId: (not set)")
        print(
            "  Add top-level \"localComputerId\" matching a computers[].id on this "
            "machine's copy of the topology (for future multi-machine sync)."
        )

    candidates = topology.computers_with_monitor_inputs()
    print(f"Computers with monitor mappings: {list(candidates) if candidates else '(none)'}")

    stored = read_active_computer_id(config_path)
    print(f"Stored active target: {stored!r}")
    print(f"Active state file: {active_state_path(config_path)}")
    if topology.input_handoff:
        ids = ", ".join(sorted(topology.input_handoff.commands))
        print(f"inputHandoff: command(s) for computer id(s): {ids}")
    else:
        print("inputHandoff: (not set)")
    if topology.input_agent:
        ids = ", ".join(sorted(topology.input_agent.targets))
        print(f"inputAgent: notify target(s) for computer id(s): {ids}")
    else:
        print("inputAgent: (not set)")
    return 0


def _sequence_preview(config_path: Path, monitor_id: str, computer_id: str) -> int:
    topology = load_topology(config_path)
    print(format_sequence_preview(topology, monitor_id, computer_id))
    return 0


def _send_key(config_path: Path, monitor_id: str, key: str) -> int:
    topology = load_topology(config_path)
    try:
        monitor = topology.monitors[monitor_id]
    except KeyError as exc:
        raise ConfigError(f"Unknown monitor id: {monitor_id}") from exc

    if monitor.backend not in AUTOMATED_MONITOR_BACKENDS:
        raise ConfigError(
            f"send-key only supports {', '.join(sorted(AUTOMATED_MONITOR_BACKENDS))} "
            f"(monitor {monitor.id} uses {monitor.backend!r})"
        )

    print(f"Sending {key} to {monitor.name}")
    _backend_for(monitor).send_key(key)
    return 0


def _backend_for(monitor: Monitor) -> SamsungTizenBackend:
    if monitor.backend != "samsung-tizen":
        raise ConfigError(
            f"Monitor {monitor.id} uses unsupported backend {monitor.backend}"
        )

    return SamsungTizenBackend(
        SamsungTizenConfig.from_dict(monitor.backend_config)
    )


if __name__ == "__main__":
    raise SystemExit(main())
