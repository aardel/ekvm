"""Phase 3: optional command hook after monitor switching (Barrier / Input Leap / scripts)."""

from __future__ import annotations

import shlex
import subprocess
import sys

from ekvm.config import InputHandoff, Topology


def argv_for_switch_target(
    handoff: InputHandoff, topology: Topology, computer_id: str
) -> list[str] | None:
    """Return argv for ``computer_id``, or ``None`` if no command is configured."""

    tpl = handoff.commands.get(computer_id)
    if not tpl:
        return None
    comp = topology.computer(computer_id)
    local = topology.local_computer_id or ""
    return [
        _substitute(
            s,
            computer_id=computer_id,
            computer_name=comp.name,
            local_computer_id=local,
        )
        for s in tpl
    ]


def _substitute(
    s: str,
    *,
    computer_id: str,
    computer_name: str,
    local_computer_id: str,
) -> str:
    return (
        s.replace("{computerId}", computer_id)
        .replace("{computerName}", computer_name)
        .replace("{localComputerId}", local_computer_id)
    )


def run_input_handoff_after_monitors(
    topology: Topology,
    computer_id: str,
    *,
    dry_run: bool,
) -> int:
    """Run configured input handoff for ``computer_id``. Returns 0 on success or skip."""

    handoff = topology.input_handoff
    if handoff is None:
        return 0

    argv = argv_for_switch_target(handoff, topology, computer_id)
    if argv is None:
        return 0

    quoted = shlex.join(argv)
    if dry_run:
        print(f"Input handoff: (would run {quoted})")
        return 0

    print(f"Input handoff: running {quoted}")
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=handoff.timeout_seconds,
            shell=False,
        )
    except FileNotFoundError as exc:
        print(f"Input handoff failed (executable not found): {exc}", file=sys.stderr)
        return 1
    except subprocess.TimeoutExpired:
        print(
            f"Input handoff timed out after {handoff.timeout_seconds} seconds.",
            file=sys.stderr,
        )
        return 1
    except OSError as exc:
        print(f"Input handoff failed: {exc}", file=sys.stderr)
        return 1

    if proc.returncode != 0:
        print(
            f"Input handoff exited with code {proc.returncode}.",
            file=sys.stderr,
        )
        if proc.stdout.strip():
            print(proc.stdout, file=sys.stderr, end="")
        if proc.stderr.strip():
            print(proc.stderr, file=sys.stderr, end="")
        return 1

    return 0
