#!/usr/bin/env python3
# =============================================================================
#  m7-remote.py  v2  --  Samsung Smart Monitor M7 LAN controller
# =============================================================================
#  Controls the M7 over its Tizen WebSocket API (the same one Home Assistant
#  uses for Samsung TVs). Required because DDC/CI is broken on the M70D over
#  USB-C / DP-alt (confirmed: 'iokit/?' error from m1ddc).
#
#  PREREQS:
#     pip3 install --user samsungtvws
#     The M7 must be ON and on the same LAN/subnet as this machine.
#
#  TYPICAL USE FLOW (do once):
#     m7-remote.py discover                  # SSDP scan for the M7
#     m7-remote.py pair --host 192.168.x.y   # pair (accept prompt on the M7)
#     m7-remote.py interactive               # manually find what keys work
#     m7-remote.py probe                     # OR: structured timed walk
#                                            #     add --vertical if menu
#                                            #     is a vertical list
#     m7-remote.py set mac KEY_SOURCE,KEY_DOWN,KEY_ENTER   # save sequence
#     m7-remote.py set pc  KEY_SOURCE,KEY_DOWN,KEY_DOWN,KEY_ENTER
#
#  DAILY:
#     m7-remote.py mac          # switch to this Mac (USB-C)
#     m7-remote.py pc           # switch to the Windows PC (HDMI)
#     m7-remote.py toggle       # flip between mac and pc
#     m7-remote.py status       # show saved config
#     m7-remote.py power        # toggle monitor power
#     m7-remote.py source       # open source picker
#     m7-remote.py key KEY_X    # send any raw Tizen key (debug)
#
#  Config:  ~/.m7-remote.json
#  Token:   ~/.m7-remote.token  (auto-created on first pair)
# =============================================================================

import argparse
import json
import socket
import sys
import time
from pathlib import Path

CONFIG_PATH = Path.home() / ".m7-remote.json"
TOKEN_PATH  = Path.home() / ".m7-remote.token"

# How many key presses to force the menu cursor to position 0.
# 10 is overkill on a list of 4-5 items, which is what we want.
FORCE_HOME_COUNT = 10

# Delay between key presses, in seconds. Tizen drops keys if too fast.
KEY_DELAY = 0.35

# Pause at each menu position during the timed walk.
WALK_DWELL = 3.0


# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------

def load_config():
    if CONFIG_PATH.exists():
        return json.loads(CONFIG_PATH.read_text())
    return {}


def save_config(cfg):
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2))


def get_tv(cfg, timeout=30):
    """Build a fresh SamsungTVWS client from config."""
    try:
        from samsungtvws import SamsungTVWS
    except ImportError:
        sys.exit("samsungtvws not installed. Run:  pip3 install --user samsungtvws")

    host = cfg.get('host')
    if not host:
        sys.exit("no host configured. Run:  m7-remote.py pair --host <ip>")

    return SamsungTVWS(
        host=host,
        port=8002,
        token_file=str(TOKEN_PATH),
        name='m7-remote',
        timeout=timeout,
    )


# ---------------------------------------------------------------------------
# Robust key sender (handles stale-connection Broken Pipe / Connection Reset)
# ---------------------------------------------------------------------------

class TVSession:
    """
    Holds one SamsungTVWS connection and transparently reconnects if Tizen
    drops it mid-sequence (idle timeout, monitor sleep, etc.)
    """
    def __init__(self, cfg):
        self.cfg = cfg
        self.tv = None

    def _open(self):
        self.tv = get_tv(self.cfg)

    def send(self, key, delay=KEY_DELAY, retries=3):
        last_err = None
        for attempt in range(retries):
            try:
                if self.tv is None:
                    self._open()
                self.tv.send_key(key)
                time.sleep(delay)
                return
            except (BrokenPipeError, ConnectionResetError, OSError,
                    ConnectionError) as e:
                last_err = e
                try:
                    if self.tv:
                        self.tv.close()
                except Exception:
                    pass
                self.tv = None
                time.sleep(0.6)
        raise RuntimeError(f"send_key('{key}') failed after {retries} attempts: {last_err}")

    def send_many(self, keys, delay=KEY_DELAY):
        for k in keys:
            self.send(k, delay=delay)


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

def cmd_discover(args):
    """SSDP scan for Samsung Tizen devices on the LAN."""
    print("Scanning LAN via SSDP for ~5 seconds...")
    msg = (
        'M-SEARCH * HTTP/1.1\r\n'
        'HOST: 239.255.255.250:1900\r\n'
        'MAN: "ssdp:discover"\r\n'
        'MX: 3\r\n'
        'ST: ssdp:all\r\n\r\n'
    ).encode()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    sock.settimeout(5)
    sock.sendto(msg, ('239.255.255.250', 1900))

    found = {}
    try:
        while True:
            data, addr = sock.recvfrom(8192)
            text = data.decode('utf-8', errors='ignore').lower()
            if any(s in text for s in ('samsung', 'tizen', 'm70', 'smart monitor')):
                if addr[0] not in found:
                    found[addr[0]] = True
                    for line in text.splitlines():
                        if line.startswith('server:') or line.startswith('st:'):
                            print(f"  {addr[0]:<16}  {line.strip()}")
                            break
                    else:
                        print(f"  {addr[0]:<16}  Samsung/Tizen device")
    except socket.timeout:
        pass

    if not found:
        print()
        print("No Samsung devices found via SSDP.")
        print("Find the IP manually on the M7:")
        print("  Menu -> Settings -> General/Network -> Network Status")
    else:
        print()
        print(f"Found {len(found)} candidate(s). Pair with:")
        for ip in found:
            print(f"  m7-remote.py pair --host {ip}")


# ---------------------------------------------------------------------------
# Pairing
# ---------------------------------------------------------------------------

def cmd_pair(args):
    """Establish initial token by connecting; M7 shows allow-prompt."""
    cfg = load_config()
    host = args.host or cfg.get('host')
    if not host:
        sys.exit("--host required for first pair (e.g. --host 192.168.1.42)")

    print(f"Connecting to {host}:8002 ...")
    print("--> WATCH THE M7: accept the 'Allow this device?' prompt now.")

    cfg['host'] = host
    save_config(cfg)

    try:
        session = TVSession(cfg)
        session.send('KEY_VOLUP', delay=0.4)
        session.send('KEY_VOLDOWN', delay=0.4)
    except Exception as e:
        sys.exit(
            f"pairing failed: {e}\n"
            "Common causes:\n"
            "  * Did not accept the prompt on the M7 in time (re-run pair)\n"
            "  * Monitor is off / sleeping (wake it first)\n"
            "  * Wrong IP\n"
            "  * Firewall blocking port 8002\n"
            "  * Mac and M7 are on different subnets/VLANs"
        )

    print(f"OK paired. Token: {TOKEN_PATH}")
    print(f"     Config: {CONFIG_PATH}")
    print()
    print("Next, try:  m7-remote.py interactive")
    print("    or:    m7-remote.py probe   (use --vertical if needed)")


# ---------------------------------------------------------------------------
# Interactive REPL — manually explore which keys do what
# ---------------------------------------------------------------------------

INTERACTIVE_HELP = """
Single-letter shortcuts:
  s   KEY_SOURCE       (open Connected Devices / source menu)
  h   KEY_HDMI         (cycle HDMI inputs on some firmwares)
  m   KEY_MENU         (open Tizen settings menu)
  o   KEY_HOME         (Smart Hub home)
  e   KEY_ENTER
  b   KEY_RETURN       (back)
  u   KEY_UP
  d   KEY_DOWN
  l   KEY_LEFT
  r   KEY_RIGHT
  p   KEY_POWER
  +   KEY_VOLUP
  -   KEY_VOLDOWN

You can also type multiple in a row, e.g.   sddde   = SOURCE, DOWN, DOWN, DOWN, ENTER
Or a count, e.g.                            d 4     = DOWN x 4

Other:
  raw KEY_NAME         send any Tizen key (e.g. raw KEY_HDMI1)
  rec on               start recording keys typed in this session
  rec off              stop recording, print the sequence
  rec save LABEL       save the recorded sequence as 'mac' / 'pc' / etc.
  rec clear            wipe the recording buffer
  show                 show recorded sequence so far
  delay N              set inter-key delay (default 0.35s)
  help / ?             show this help
  quit / q             exit
"""

SHORTCUTS = {
    's': 'KEY_SOURCE',
    'h': 'KEY_HDMI',
    'm': 'KEY_MENU',
    'o': 'KEY_HOME',
    'e': 'KEY_ENTER',
    'b': 'KEY_RETURN',
    'u': 'KEY_UP',
    'd': 'KEY_DOWN',
    'l': 'KEY_LEFT',
    'r': 'KEY_RIGHT',
    'p': 'KEY_POWER',
    '+': 'KEY_VOLUP',
    '-': 'KEY_VOLDOWN',
}


def cmd_interactive(args):
    cfg = load_config()
    session = TVSession(cfg)
    recording = False
    recorded = []
    delay = KEY_DELAY

    print("=== m7-remote interactive ===")
    print("Type 'help' for shortcuts, 'q' to quit.")
    print()

    while True:
        try:
            line = input("m7> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue

        if line in ('q', 'quit', 'exit'):
            break
        if line in ('help', '?', 'h?'):
            print(INTERACTIVE_HELP)
            continue
        if line.startswith('delay '):
            try:
                delay = float(line.split()[1])
                print(f"  delay = {delay}s")
            except (IndexError, ValueError):
                print("  usage: delay 0.4")
            continue
        if line == 'show':
            print(f"  recorded ({len(recorded)} keys): {','.join(recorded) or '(empty)'}")
            continue
        if line == 'rec on':
            recording = True
            recorded = []
            print("  recording started (cleared previous)")
            continue
        if line == 'rec off':
            recording = False
            print(f"  recording stopped. Sequence: {','.join(recorded) or '(empty)'}")
            continue
        if line == 'rec clear':
            recorded = []
            print("  recording cleared")
            continue
        if line.startswith('rec save '):
            label = line[len('rec save '):].strip()
            if not label:
                print("  usage: rec save mac")
                continue
            if not recorded:
                print("  nothing recorded yet")
                continue
            inputs_cfg = cfg.setdefault('inputs', {})
            inputs_cfg[label] = {
                'method': 'raw_keys',
                'keys': list(recorded),
            }
            save_config(cfg)
            print(f"  saved '{label}' = {','.join(recorded)}")
            continue
        if line.startswith('raw '):
            key = line[4:].strip()
            if not key.startswith('KEY_'):
                key = 'KEY_' + key.upper()
            try:
                session.send(key, delay=delay)
                print(f"  sent {key}")
                if recording:
                    recorded.append(key)
            except Exception as e:
                print(f"  ERROR: {e}")
            continue
        if line in SHORTCUTS:
            key = SHORTCUTS[line]
            try:
                session.send(key, delay=delay)
                print(f"  sent {key}")
                if recording:
                    recorded.append(key)
            except Exception as e:
                print(f"  ERROR: {e}")
            continue
        # multi-char shortcut string, e.g. "sddde"
        if all(c in SHORTCUTS for c in line):
            for c in line:
                key = SHORTCUTS[c]
                try:
                    session.send(key, delay=delay)
                    if recording:
                        recorded.append(key)
                except Exception as e:
                    print(f"  ERROR on {key}: {e}")
                    break
            print(f"  sent {len(line)} keys")
            continue
        # "<shortcut> N"  -> send N times
        parts = line.split()
        if len(parts) == 2 and parts[0] in SHORTCUTS and parts[1].isdigit():
            key = SHORTCUTS[parts[0]]
            n = int(parts[1])
            for _ in range(n):
                try:
                    session.send(key, delay=delay)
                    if recording:
                        recorded.append(key)
                except Exception as e:
                    print(f"  ERROR: {e}")
                    break
            print(f"  sent {key} x{n}")
            continue

        print(f"  unknown: {line}   (try: help)")

    print("bye")


# ---------------------------------------------------------------------------
# Probe — timed walk through menu positions
# ---------------------------------------------------------------------------

def cmd_probe(args):
    """
    Open source menu, force cursor to position 0, then walk through N
    positions with timed pauses. User watches the M7 the whole walk
    (does NOT type during it -- prevents WS idle timeout). At the end,
    user reports which positions are MAC and PC.
    """
    cfg = load_config()
    session = TVSession(cfg)

    nav_forward = 'KEY_DOWN' if args.vertical else 'KEY_RIGHT'
    nav_home    = 'KEY_UP'   if args.vertical else 'KEY_LEFT'

    n_steps = args.steps

    print("=== M7 input probe (timed walk) ===")
    print()
    print("HOW THIS WORKS:")
    print("  1. I will open the source menu (KEY_SOURCE)")
    print(f"  2. Force cursor to position 0 with {FORCE_HOME_COUNT}x {nav_home}")
    print(f"  3. Walk through {n_steps} positions, pausing {WALK_DWELL}s at each")
    print("  4. During the walk: WATCH THE M7, do not type")
    print("  5. At the end: tell me which position is MAC and which is PC")
    print()
    print("VISIBILITY TIP:")
    print("  Have the M7 on USB-C (your Mac) before starting. The source menu")
    print("  will overlay on top of your Mac's screen, so you see this terminal")
    print("  AND the menu at the same time.")
    print()
    if args.vertical:
        print("  mode: VERTICAL menu navigation (DOWN/UP)")
    else:
        print("  mode: HORIZONTAL menu navigation (RIGHT/LEFT)")
        print("  Tip: if positions don't change during walk, re-run with --vertical")
    print()
    input("Press ENTER when ready (then look at the M7)...")

    # ----- walk starts; NO user input from here until walk finishes -----
    print()
    print("  -> opening source menu (KEY_SOURCE)")
    session.send('KEY_SOURCE')
    time.sleep(1.5)

    print(f"  -> forcing to position 0 ({FORCE_HOME_COUNT}x {nav_home})")
    for _ in range(FORCE_HOME_COUNT):
        session.send(nav_home, delay=0.2)
    time.sleep(1.0)

    print()
    print(f"  >>> POSITION 0  (look at M7)")
    time.sleep(WALK_DWELL)

    for i in range(1, n_steps):
        session.send(nav_forward)
        print(f"  >>> POSITION {i}  (look at M7)")
        time.sleep(WALK_DWELL)

    print()
    print("  -> closing menu (KEY_RETURN)")
    try:
        session.send('KEY_RETURN')
    except Exception:
        pass
    # ----- walk ends -----

    print()
    print("Walk complete.")
    print("Switch the M7 back to USB-C if it isn't already, then answer:")
    print()

    def ask_pos(label):
        while True:
            ans = input(f"  Position number that highlighted {label} "
                        f"(0-{n_steps-1}, or 'skip'): ").strip().lower()
            if ans == 'skip':
                return None
            if ans.isdigit() and 0 <= int(ans) < n_steps:
                return int(ans)
            print(f"    not a valid position; enter 0..{n_steps-1} or 'skip'")

    mac_pos = ask_pos("MAC (USB-C)")
    pc_pos  = ask_pos("PC  (HDMI)")

    inputs_cfg = cfg.setdefault('inputs', {})

    def build_seq(idx):
        seq = ['KEY_SOURCE']
        seq += [nav_home] * FORCE_HOME_COUNT
        seq += [nav_forward] * idx
        seq += ['KEY_ENTER']
        return seq

    saved = []
    if mac_pos is not None:
        inputs_cfg['mac'] = {'method': 'raw_keys', 'keys': build_seq(mac_pos)}
        saved.append(f"mac -> position {mac_pos}")
    if pc_pos is not None:
        inputs_cfg['pc']  = {'method': 'raw_keys', 'keys': build_seq(pc_pos)}
        saved.append(f"pc  -> position {pc_pos}")

    if not saved:
        print("nothing saved.")
        return

    save_config(cfg)
    print()
    print("Saved:")
    for s in saved:
        print(f"  {s}")
    print()
    print("Try:  m7-remote.py mac   |   m7-remote.py pc   |   m7-remote.py toggle")


# ---------------------------------------------------------------------------
# Set (manual sequence override)
# ---------------------------------------------------------------------------

def cmd_set(args):
    """Manually save a key sequence for a label, e.g.:
       m7-remote.py set mac KEY_SOURCE,KEY_DOWN,KEY_ENTER
    """
    cfg = load_config()
    keys = [k.strip() for k in args.sequence.split(',') if k.strip()]
    if not keys:
        sys.exit("empty sequence")
    bad = [k for k in keys if not k.startswith('KEY_')]
    if bad:
        sys.exit(f"these don't look like Tizen keys: {bad}")
    inputs_cfg = cfg.setdefault('inputs', {})
    inputs_cfg[args.label] = {'method': 'raw_keys', 'keys': keys}
    save_config(cfg)
    print(f"saved '{args.label}': {','.join(keys)}")


# ---------------------------------------------------------------------------
# Switching
# ---------------------------------------------------------------------------

def _switch_to(cfg, label):
    inputs = cfg.get('inputs', {})
    info = inputs.get(label)
    if not info:
        sys.exit(f"no '{label}' mapping in config. "
                 f"Run 'probe' or 'interactive' or use 'set'.")

    method = info.get('method')
    if method == 'raw_keys':
        keys = info.get('keys', [])
    elif method == 'source_menu':
        # legacy v1 config -> rebuild as raw_keys on the fly
        idx = info.get('index', 0)
        keys = ['KEY_SOURCE'] + ['KEY_LEFT'] * FORCE_HOME_COUNT \
             + ['KEY_RIGHT'] * idx + ['KEY_ENTER']
    else:
        sys.exit(f"unknown method: {method}")

    if not keys:
        sys.exit(f"empty key sequence for '{label}'")

    print(f"--> {label}: {','.join(keys)}")
    session = TVSession(cfg)
    session.send_many(keys)

    cfg['last'] = label
    save_config(cfg)


def cmd_mac(args):    _switch_to(load_config(), 'mac')
def cmd_pc(args):     _switch_to(load_config(), 'pc')

def cmd_toggle(args):
    cfg = load_config()
    last = cfg.get('last', '')
    target = 'pc' if last == 'mac' else 'mac'
    _switch_to(cfg, target)


# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------

def cmd_key(args):
    cfg = load_config()
    session = TVSession(cfg)
    for k in args.keys:
        if not k.startswith('KEY_'):
            k = 'KEY_' + k.upper()
        session.send(k, delay=args.delay)
        print(f"sent {k}")

def cmd_source(args):
    TVSession(load_config()).send('KEY_SOURCE')

def cmd_power(args):
    TVSession(load_config()).send('KEY_POWER')

def cmd_status(args):
    cfg = load_config()
    print(f"config: {CONFIG_PATH}")
    print(f"token:  {TOKEN_PATH}  {'(exists)' if TOKEN_PATH.exists() else '(MISSING)'}")
    print()
    print(json.dumps(cfg, indent=2))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    p = argparse.ArgumentParser(
        description="Samsung Smart Monitor M7 LAN controller (v2)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = p.add_subparsers(dest='cmd', required=True, metavar='COMMAND')

    sub.add_parser('discover', help='SSDP scan for the M7').set_defaults(func=cmd_discover)

    sp = sub.add_parser('pair', help='one-time pairing')
    sp.add_argument('--host', help='M7 IP address')
    sp.set_defaults(func=cmd_pair)

    sp = sub.add_parser('probe', help='timed walk through source menu')
    sp.add_argument('--vertical', action='store_true',
                    help='use DOWN/UP instead of RIGHT/LEFT (vertical lists)')
    sp.add_argument('--steps', type=int, default=8,
                    help='how many positions to walk through (default 8)')
    sp.set_defaults(func=cmd_probe)

    sub.add_parser('interactive', help='REPL: send keys interactively'
                   ).set_defaults(func=cmd_interactive)

    sp = sub.add_parser('set', help='manually save a key sequence')
    sp.add_argument('label', help="e.g. 'mac' or 'pc'")
    sp.add_argument('sequence', help='comma-separated KEY_XXX list')
    sp.set_defaults(func=cmd_set)

    sub.add_parser('mac',    help='switch M7 to MAC').set_defaults(func=cmd_mac)
    sub.add_parser('pc',     help='switch M7 to PC').set_defaults(func=cmd_pc)
    sub.add_parser('toggle', help='flip mac/pc').set_defaults(func=cmd_toggle)
    sub.add_parser('source', help='open source picker').set_defaults(func=cmd_source)
    sub.add_parser('power',  help='toggle power').set_defaults(func=cmd_power)
    sub.add_parser('status', help='show config').set_defaults(func=cmd_status)

    sp = sub.add_parser('key', help='send raw Tizen key(s)')
    sp.add_argument('keys', nargs='+', help='e.g. KEY_HDMI KEY_DOWN KEY_ENTER')
    sp.add_argument('--delay', type=float, default=KEY_DELAY,
                    help=f'seconds between keys (default {KEY_DELAY})')
    sp.set_defaults(func=cmd_key)

    args = p.parse_args()
    try:
        args.func(args)
    except KeyboardInterrupt:
        print("\naborted")
        sys.exit(130)


if __name__ == '__main__':
    main()
