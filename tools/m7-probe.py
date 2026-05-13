#!/usr/bin/env python3
# =============================================================================
#  m7-probe.py  v2  --  Systematic key-probe with auto-ping verification
# =============================================================================
#  Companion to m7-remote.py. Uses the same ~/.m7-remote.json config and
#  ~/.m7-remote.token pairing. Tries a list of candidate Tizen keys and
#  AUTO-VERIFIES the WS is still alive after each one via a silent ping.
#
#  Each test cycle:
#     1. send candidate key
#     2. pause 4s (you watch the M7)
#     3. silently send a ping pair (VOL+/VOL-) and check it succeeds
#     4. ask: reaction? [y/n/s/b/q]
#     5. log result + ping status to ~/.m7-probe-results.md
#
#  This pins down 4 possible outcomes per key:
#     YES + ping OK     -> key works, M7 reacted
#     no  + ping OK     -> key delivered but firmware ignored (definitive!)
#     no  + ping FAIL   -> key may have crashed the WS (suspect)
#     YES + ping FAIL   -> key did something AND broke comms
#
#  USAGE:
#     m7-probe.py list                       # show built-in candidate list
#     m7-probe.py run                        # probe the built-in list
#     m7-probe.py run --keys-file my.txt     # probe a custom list
#     m7-probe.py run --resume               # continue from last interruption
#     m7-probe.py run --no-ping              # disable ping (old behavior)
#     m7-probe.py run --pause 6              # change post-send pause (sec)
#     m7-probe.py report                     # show results summary
#     m7-probe.py reset                      # wipe results and start over
#
#  RESULTS:
#     ~/.m7-probe-results.md     human-readable
#     ~/.m7-probe-state.json     machine state for --resume
# =============================================================================

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

CONFIG_PATH  = Path.home() / ".m7-remote.json"
TOKEN_PATH   = Path.home() / ".m7-remote.token"
REPORT_PATH  = Path.home() / ".m7-probe-results.md"
STATE_PATH   = Path.home() / ".m7-probe-state.json"

DEFAULT_PAUSE = 4.0
PING_TIMEOUT  = 6.0   # seconds total budget for the ping check


# ---------------------------------------------------------------------------
# Candidate keys — combined from kdschlosser, jaruba, Samsung Tizen dev docs,
# and Tavicu's command list. Ordered by likelihood of doing something useful
# on a Smart Monitor.
# ---------------------------------------------------------------------------

CANDIDATE_KEYS = [
    # --- direct HDMI selection (legacy-era but may still exist in firmware table)
    ("KEY_HDMI1",       "Direct HDMI-1 select (kdschlosser extended)"),
    ("KEY_HDMI2",       "Direct HDMI-2 select"),
    ("KEY_HDMI3",       "Direct HDMI-3 select"),
    ("KEY_HDMI4",       "Direct HDMI-4 select"),

    # --- baseline (known working)
    ("KEY_HDMI",        "Cycle through HDMI/connected inputs (known working)"),
    ("KEY_SOURCE",      "Open source menu (known working but flaky)"),

    # --- PC / DisplayPort / USB-C candidates
    ("KEY_PC",          "PC input (older Samsung designation)"),
    ("KEY_DP",          "DisplayPort (undocumented but plausible)"),
    ("KEY_USB",         "USB / USB-C input"),
    ("KEY_DVI",         "DVI input (sometimes aliased to USB-C)"),

    # --- TV-side / smart hub
    ("KEY_TV",          "TV / Smart Hub home"),
    ("KEY_DTV",         "Digital TV"),
    ("KEY_ANTENA",      "Analog TV (Samsung's spelling)"),
    ("KEY_HOME",        "Smart Hub home button"),
    ("KEY_AMBIENT",     "Ambient Mode (Smart Monitor feature)"),

    # --- legacy connector inputs
    ("KEY_AV1",         "AV-1 / composite"),
    ("KEY_AV2",         "AV-2"),
    ("KEY_AV3",         "AV-3"),
    ("KEY_COMPONENT1",  "Component-1"),
    ("KEY_COMPONENT2",  "Component-2"),
    ("KEY_SVIDEO1",     "S-Video-1"),
    ("KEY_SVIDEO2",     "S-Video-2"),
    ("KEY_SVIDEO3",     "S-Video-3"),

    # --- CEC / Anynet / device-connect
    ("KEY_ANYNET",      "Anynet+ / HDMI-CEC"),
    ("KEY_ANYVIEW",     "AnyView Cast / Screen Mirroring"),
    ("KEY_LINK",        "Link (HDMI-CEC source switch)"),
    ("KEY_DEVICE_CONNECT", "Device Connect (M-series specific)"),

    # --- extended slot keys (vendor-defined; sometimes used for inputs)
    ("KEY_EXT1",        "Extended slot 1"),
    ("KEY_EXT2",        "Extended slot 2"),
    ("KEY_EXT3",        "Extended slot 3"),
    ("KEY_EXT4",        "Extended slot 4"),
    ("KEY_EXT9",        "Extended slot 9"),
    ("KEY_EXT10",       "Extended slot 10"),
    ("KEY_EXT11",       "Extended slot 11"),
    ("KEY_EXT12",       "Extended slot 12"),

    # --- screen mirroring / casting (Smart Monitor features)
    ("KEY_PCMODE",      "PC Mode"),
    ("KEY_W_LINK",      "Wireless Link"),
    ("KEY_DTV_LINK",    "DTV Link"),

    # --- Tizen developer JS-API names (worth trying — may bypass aliases)
    ("Source",          "Tizen JS API name for source"),
    ("Source0",         "Tizen JS API source 0"),
    ("Source1",         "Tizen JS API source 1"),
]


# ---------------------------------------------------------------------------
# Setup / IO
# ---------------------------------------------------------------------------

def load_config():
    if not CONFIG_PATH.exists():
        sys.exit(f"no config at {CONFIG_PATH}. Run 'm7-remote.py pair' first.")
    return json.loads(CONFIG_PATH.read_text())


def get_tv(cfg):
    try:
        from samsungtvws import SamsungTVWS
    except ImportError:
        sys.exit("samsungtvws not installed.\n"
                 "  pip install --user samsungtvws  (or: python -m pip ...)")
    return SamsungTVWS(
        host=cfg['host'], port=8002,
        token_file=str(TOKEN_PATH),
        name='m7-probe',
        timeout=PING_TIMEOUT,
    )


def send_one(cfg, key):
    """Open WS, send one key, close. Raises on failure."""
    tv = get_tv(cfg)
    try:
        tv.send_key(key)
    finally:
        try:
            tv.close()
        except Exception:
            pass


def ping(cfg):
    """
    Send VOL+ then VOL- (net-zero volume change, audible OSD beep on M7).
    Returns (ok: bool, err: str|None).

    We send BOTH keys in the same fresh WS so this is a real round-trip
    check. If the first send raises, comms is dead.
    """
    try:
        tv = get_tv(cfg)
        try:
            tv.send_key('KEY_VOLUP')
            time.sleep(0.25)
            tv.send_key('KEY_VOLDOWN')
            return True, None
        finally:
            try:
                tv.close()
            except Exception:
                pass
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def load_state():
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text())
    return {"results": {}, "last_index": -1}


def save_state(state):
    STATE_PATH.write_text(json.dumps(state, indent=2))


def append_report(line):
    REPORT_PATH.open('a').write(line + "\n")


def init_report_if_new():
    if REPORT_PATH.exists():
        return
    REPORT_PATH.write_text(
        "# M7 key probe results\n\n"
        f"Started: {datetime.now().isoformat(timespec='seconds')}\n\n"
        "| Key | Reaction | Ping after | Notes |\n"
        "|-----|----------|------------|-------|\n"
    )


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_list(args):
    print(f"{len(CANDIDATE_KEYS)} candidate keys (built-in list):\n")
    for key, desc in CANDIDATE_KEYS:
        print(f"  {key:<22}  {desc}")


def load_keys_from_file(path):
    keys = []
    with open(path) as f:
        for raw in f:
            line = raw.split('#', 1)[0].strip()
            if not line:
                continue
            parts = line.split(None, 1)
            keys.append((parts[0], parts[1] if len(parts) > 1 else ""))
    return keys


def cmd_run(args):
    cfg = load_config()
    keys = (load_keys_from_file(args.keys_file)
            if args.keys_file else CANDIDATE_KEYS)

    state = load_state() if args.resume else {"results": {}, "last_index": -1}
    init_report_if_new()

    start_idx = state["last_index"] + 1 if args.resume else 0
    if args.resume and start_idx >= len(keys):
        print("nothing left to probe; all keys done.")
        return

    print(f"=== m7-probe v2: testing {len(keys) - start_idx} key(s) ===")
    print(f"Post-send pause:  {args.pause}s")
    print(f"Auto-ping check:  {'ON' if not args.no_ping else 'OFF'}")
    print(f"Report file:      {REPORT_PATH}")
    print()
    print("Each cycle:")
    print("  1. send candidate key")
    print(f"  2. wait {args.pause}s (you watch the M7)")
    if not args.no_ping:
        print("  3. silent VOL+/- ping to verify WS still alive")
    print("  4. you answer: did the candidate key cause a visible reaction?")
    print()
    print("Reaction answers:")
    print("  y/yes    -> something visible happened (you'll describe it)")
    print("  n/no     -> nothing visible")
    print("  s/skip   -> couldn't tell, inconclusive")
    print("  b/back   -> redo the previous key")
    print("  q/quit   -> stop here (resume later with --resume)")
    print()
    if not args.no_ping:
        print("Note: the ping briefly bumps volume up then back down — you'll")
        print("      see/hear the M7's volume OSD pop up. That's expected.")
        print()
    print("Keep the M7 on USB-C (your Mac) so the terminal stays visible.")
    print()
    input("Press ENTER to begin...")
    print()

    i = start_idx
    while i < len(keys):
        key, desc = keys[i]
        print(f"--- [{i+1}/{len(keys)}]  {key}")
        if desc:
            print(f"     ({desc})")

        # 1. send the candidate
        try:
            send_one(cfg, key)
            sent_ok = True
            send_err = None
            print(f"     sent OK")
        except Exception as e:
            sent_ok = False
            send_err = f"{type(e).__name__}: {e}"
            print(f"     SEND FAILED: {send_err}")

        # 2. pause
        if sent_ok:
            print(f"     waiting {args.pause}s ... watch the M7")
            time.sleep(args.pause)

        # 3. ping
        ping_ok = None
        ping_err = None
        if not args.no_ping:
            print(f"     ping (VOL+/-) ...", end=' ', flush=True)
            ping_ok, ping_err = ping(cfg)
            if ping_ok:
                print("OK  (WS alive)")
            else:
                print(f"FAIL  ({ping_err})")
                print(f"     >>> WS broken after sending {key}.")
                print(f"     >>> If this happens for many keys in a row, the")
                print(f"     >>> M7 may have rebooted or comms went down.")

        # 4. ask user
        while True:
            ans = input("     reaction? [y/n/s/b/q]: ").strip().lower()
            if ans in ('y', 'yes'):
                detail = input("     describe what happened: ").strip()
                state["results"][key] = {
                    "reaction": "YES", "notes": detail,
                    "sent_ok": sent_ok, "send_err": send_err,
                    "ping_ok": ping_ok, "ping_err": ping_err,
                }
                ping_col = "" if ping_ok is None else ("OK" if ping_ok else "FAIL")
                append_report(f"| `{key}` | YES | {ping_col} | {detail} |")
                break
            if ans in ('n', 'no'):
                state["results"][key] = {
                    "reaction": "no", "notes": "",
                    "sent_ok": sent_ok, "send_err": send_err,
                    "ping_ok": ping_ok, "ping_err": ping_err,
                }
                ping_col = "" if ping_ok is None else ("OK" if ping_ok else "FAIL")
                note = send_err or (ping_err if ping_ok is False else "")
                append_report(f"| `{key}` | no | {ping_col} | {note} |")
                break
            if ans in ('s', 'skip'):
                state["results"][key] = {
                    "reaction": "?", "notes": "inconclusive",
                    "sent_ok": sent_ok, "send_err": send_err,
                    "ping_ok": ping_ok, "ping_err": ping_err,
                }
                ping_col = "" if ping_ok is None else ("OK" if ping_ok else "FAIL")
                append_report(f"| `{key}` | ? | {ping_col} | inconclusive |")
                break
            if ans in ('b', 'back'):
                if i == 0:
                    print("     can't go back; this is the first key")
                    continue
                i -= 1
                state["last_index"] = i - 1
                save_state(state)
                break
            if ans in ('q', 'quit'):
                state["last_index"] = i - 1
                save_state(state)
                print()
                print(f"Stopped at index {i}. Resume:  m7-probe.py run --resume")
                return
            print("     answer y / n / s / b / q")

        if ans in ('b', 'back'):
            continue

        state["last_index"] = i
        save_state(state)
        i += 1
        print()

    print()
    print("=== ALL KEYS TESTED ===")
    cmd_report(args)


def cmd_report(args):
    state = load_state()
    results = state.get("results", {})
    if not results:
        print("no results yet. Run 'm7-probe.py run' first.")
        return

    yes_alive = []
    yes_dead  = []
    no_alive  = []
    no_dead   = []
    inc       = []

    for k, v in results.items():
        ping = v.get("ping_ok")
        r = v["reaction"]
        if r == "YES" and ping is not False:
            yes_alive.append((k, v))
        elif r == "YES" and ping is False:
            yes_dead.append((k, v))
        elif r == "no" and ping is not False:
            no_alive.append((k, v))
        elif r == "no" and ping is False:
            no_dead.append((k, v))
        else:
            inc.append((k, v))

    print(f"\n=== M7 probe results ({len(results)} keys tested) ===\n")

    print(f"REACTED + COMMS OK ({len(yes_alive)}):    <- candidates for daily use")
    for k, v in yes_alive:
        print(f"  {k:<22}  {v['notes']}")
    print()

    if yes_dead:
        print(f"REACTED + KILLED COMMS ({len(yes_dead)}):    <- works but disruptive")
        for k, v in yes_dead:
            print(f"  {k:<22}  {v['notes']}   (ping err: {v.get('ping_err','')})")
        print()

    print(f"IGNORED + COMMS OK ({len(no_alive)}):     <- key not in firmware table")
    for k, _ in no_alive:
        print(f"  {k}")
    print()

    if no_dead:
        print(f"IGNORED + KILLED COMMS ({len(no_dead)}):   <- suspicious; may have crashed M7 WS")
        for k, v in no_dead:
            print(f"  {k:<22}  ping err: {v.get('ping_err','')}")
        print()

    if inc:
        print(f"INCONCLUSIVE ({len(inc)}):")
        for k, _ in inc:
            print(f"  {k}")
        print()

    print(f"Full markdown report: {REPORT_PATH}")


def cmd_reset(args):
    if not args.yes:
        ans = input(f"delete {STATE_PATH} and {REPORT_PATH}? [y/N]: ").strip().lower()
        if ans != 'y':
            print("aborted.")
            return
    for p in (STATE_PATH, REPORT_PATH):
        if p.exists():
            p.unlink()
            print(f"removed {p}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    p = argparse.ArgumentParser(
        description="Systematic key probe for Samsung M-series monitors (with auto-ping)")
    sub = p.add_subparsers(dest='cmd', required=True, metavar='COMMAND')

    sub.add_parser('list', help='show built-in candidate keys'
                   ).set_defaults(func=cmd_list)

    sp = sub.add_parser('run', help='probe candidate keys against the M7')
    sp.add_argument('--keys-file',
                    help='text file with one KEY_X per line (# comments OK)')
    sp.add_argument('--resume', action='store_true',
                    help='resume from last position instead of starting over')
    sp.add_argument('--no-ping', action='store_true',
                    help='skip the auto-ping verification after each key')
    sp.add_argument('--pause', type=float, default=DEFAULT_PAUSE,
                    help=f'seconds to wait after each send (default {DEFAULT_PAUSE})')
    sp.set_defaults(func=cmd_run)

    sub.add_parser('report', help='show results summary grouped by outcome'
                   ).set_defaults(func=cmd_report)

    sp = sub.add_parser('reset', help='wipe probe results and start over')
    sp.add_argument('--yes', action='store_true', help='skip confirmation')
    sp.set_defaults(func=cmd_reset)

    args = p.parse_args()
    try:
        args.func(args)
    except KeyboardInterrupt:
        print("\naborted")
        sys.exit(130)


if __name__ == '__main__':
    main()
