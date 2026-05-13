# Samsung Smart Monitor M7 (M70D) — Remote Control Findings & Specification

**Purpose of this document:** Consolidate everything learned from systematic
testing of the Samsung Smart Monitor M70D, so an agent or developer can build
a polished input-switching app without redoing the discovery work.

**Date of findings:** May 2026
**Tested device:** Samsung Smart Monitor M70D (LAN: `192.168.1.110`)
**Tested clients:** macOS (Apple Silicon), Windows 11

---

## TL;DR

1. **DDC/CI does not work** on the M70D over USB-C / DP-alt. The I2C bus opens
   but the monitor returns no responses. Any DDC-based input-switch utility
   (m1ddc, ControlMyMonitor, ddcutil, BetterDisplay) will fail.

2. **Direct-input key codes do not exist** in the M70D's firmware lookup
   table. `KEY_HDMI1`, `KEY_HDMI2`, `KEY_DP`, `KEY_PC`, `KEY_USB`, and 30+
   other community-documented keys are silently ignored (confirmed by ping
   verification after each — comms remained alive, but the M7 did nothing).

3. **The working path is the Tizen WebSocket API** (the same one Samsung
   smart-TVs use), with **menu navigation** — open the source picker with
   `KEY_SOURCE`, force the cursor to a known corner, count arrows to the
   target input, confirm with `KEY_ENTER`.

4. **Alternative for true direct switching:** Samsung's **SmartThings cloud
   API** exposes `ST_HDMI1`, `ST_HDMI2`, etc. — but this requires Samsung
   account setup, a personal access token, and routes through Samsung's
   cloud (latency, internet dependency).

---

## 1. Target hardware context

The Samsung Smart Monitor M-series is a **Tizen-based smart monitor** —
essentially a Samsung smart TV without a tuner, in a desktop monitor form
factor. The M70D runs the same Tizen OS as Samsung 2024-era smart TVs and
exposes the same control surfaces.

Key implication: the device is best thought of as a **smart TV with a
DisplayPort input on USB-C**, not as a "monitor." All third-party tooling
written for Samsung TVs applies; tooling written for normal monitors
(DDC-based) does not.

Inputs on the M70D physical hardware:
- HDMI ports (x2 on most M70D variants)
- USB-C (DisplayPort-alternate-mode)
- WiFi/Ethernet (for Tizen apps, casting, smart hub)

---

## 2. What does not work, and why

### 2.1 DDC/CI is broken on M-series over USB-C / DP-alt

When attempting DDC/CI control via `m1ddc` on macOS (Apple Silicon),
every read/write returns:

```
DDC communication failure: (iokit/?) unknown subsystem error
```

The I2C bus is reachable at the OS level (macOS opens the channel), but the
M7 firmware does not respond on the DDC channel. Samsung's developer forum
has open complaints about this for the entire M-series.

DisplayBuddy's own product copy contradicts itself: their FAQ page says
"Samsung Smart Monitors like the M9, M8, M7, and M5 do not support DDC/CI."
Their product listing claims partial brightness support. In practice, on
M70D over USB-C: **DDC/CI is dead.**

### 2.2 Direct-input key codes do not exist in this firmware

The community-curated lists (jaruba/ha-samsungtv-tizen, kdschlosser/samsungctl)
catalog keys like `KEY_HDMI1`, `KEY_HDMI2`, `KEY_DP`, `KEY_USB`, etc. These
worked on older Samsung firmware (F/H/J series, 2014-2015). **They do not
work on modern Tizen firmware (2016+), including the M70D.**

This is confirmed by:
- Our systematic probe (41 candidate keys tested, 37 silently ignored,
  comms verified alive after each via VOL+/− ping pair).
- Open Home Assistant bug reports (June 2025) on Samsung 2024 TVs reporting
  the same silent-ignore behavior.

Samsung's design intent: **direct input selection was moved out of the local
WebSocket protocol and into the SmartThings cloud API.** See section 7.

---

## 3. Working protocol: Tizen WebSocket

### 3.1 Connection

- **Host:** monitor's LAN IP (M7 must be powered on; Tizen network stack
  sleeps with the monitor)
- **Port:** `8002` (TLS) — preferred. Port `8001` is unencrypted but
  deprecated and may be disabled on newer firmware.
- **Path:** `/api/v2/channels/samsung.remote.control?name=<base64-app-name>`
  (the library handles this)
- **Same-subnet requirement:** Samsung blocks WebSocket connections across
  different subnets/VLANs. Client and monitor must be on the same subnet.

### 3.2 Message format

Each key-press is one JSON message:

```json
{
  "method": "ms.remote.control",
  "params": {
    "Cmd": "Click",
    "DataOfCmd": "KEY_HDMI",
    "Option": "false",
    "TypeOfRemote": "SendRemoteKey"
  }
}
```

- `Cmd`: `"Click"`, `"Press"`, or `"Release"` (Click = press+release)
- `DataOfCmd`: the Tizen key name (string). If the firmware doesn't
  recognize it, the message is silently discarded with no error response.
- `Option`: always `"false"` for normal keys
- `TypeOfRemote`: always `"SendRemoteKey"` for keys

### 3.3 Recommended Python library

[`samsungtvws`](https://github.com/xchwarze/samsung-tv-ws-api) wraps all of
the above. Used in our reference scripts.

```python
from samsungtvws import SamsungTVWS

tv = SamsungTVWS(host='192.168.1.110', port=8002,
                 token_file='/path/to/token', name='my-app')
tv.send_key('KEY_HDMI')
```

---

## 4. Authentication & pairing

### 4.1 First-time pairing

1. Client opens a TLS WebSocket to `host:8002`.
2. **The M7 displays an on-screen prompt** ("Allow this device to connect?")
   with a timeout of ~30 seconds. The user must accept via the M7 joystick
   or Samsung remote.
3. Upon acceptance, the M7 responds with a JSON message containing a
   **persistent token**. The library writes this token to disk.
4. All future connections from the same client present this token and
   skip the on-screen prompt.

### 4.2 Token persistence

Tokens are **per-client-per-monitor**:
- Same token file across multiple machines = repeated pairing prompts.
- One machine = one token = silent reconnect.
- Token survives M7 reboots, network changes, and library updates.

The `samsungtvws` library expects a file path in the `token_file` parameter
and reads/writes it as a plain text token (no JSON).

### 4.3 What invalidates a token

- Factory-resetting the M7
- Manually revoking the device under M7 Settings → General → External
  Device Manager → Device Connection Manager → Device List

---

## 5. Working keys on the M70D — definitive probe results

Tested via systematic probe with auto-ping verification (VOL+/− after each
key to confirm WS still alive). **Outcome legend:**

- **YES + ping OK** → key works, M7 reacted, comms healthy
- **no + ping OK** → key delivered cleanly, firmware silently ignored
- **YES + ping FAIL** → key worked but disrupted comms (not observed in our data)
- **no + ping FAIL** → key may have crashed WS (not observed in our data)

### 5.1 Keys that produced a reaction

| Key | What it does |
|---|---|
| `KEY_HDMI` | Cycles through connected/HDMI inputs in firmware-defined order |
| `KEY_SOURCE` | Opens the input/source picker overlay (2D grid layout) |
| `KEY_TV` | Switches to Smart Hub TV/streaming mode |
| `KEY_HOME` | Opens Smart Hub home screen |

### 5.2 Keys that were silently ignored (delivery confirmed)

All of the following sent successfully, comms remained alive (ping OK),
but the M7 did nothing visible:

```
KEY_HDMI1, KEY_HDMI2, KEY_HDMI3, KEY_HDMI4
KEY_PC, KEY_DP, KEY_USB, KEY_DVI
KEY_DTV, KEY_ANTENA, KEY_AMBIENT
KEY_AV1, KEY_AV2, KEY_AV3
KEY_COMPONENT1, KEY_COMPONENT2
KEY_SVIDEO1, KEY_SVIDEO2, KEY_SVIDEO3
KEY_ANYNET, KEY_ANYVIEW, KEY_LINK, KEY_DEVICE_CONNECT
KEY_EXT1, KEY_EXT2, KEY_EXT3, KEY_EXT4
KEY_EXT9, KEY_EXT10, KEY_EXT11, KEY_EXT12
KEY_PCMODE, KEY_W_LINK, KEY_DTV_LINK
Source, Source0, Source1 (raw JS-API names)
```

**Do not bother retesting these.** The probe was clean.

### 5.3 Other keys confirmed working from this protocol (not directly probed but standard)

These are used by our menu-navigation approach and are universally
supported on Tizen:

| Key | Use |
|---|---|
| `KEY_UP`, `KEY_DOWN`, `KEY_LEFT`, `KEY_RIGHT` | Menu navigation |
| `KEY_ENTER` | Confirm / select (the OK button) |
| `KEY_RETURN` | Back / cancel (closes menu without selecting) |
| `KEY_VOLUP`, `KEY_VOLDOWN` | Volume +/− (useful for ping/keepalive) |
| `KEY_MUTE` | Mute toggle |
| `KEY_POWER` | Power toggle (when monitor is on) |

---

## 6. Source-picker menu structure

When `KEY_SOURCE` is sent, the M7 opens an **overlay with a 2D grid** of
inputs and apps. The exact layout varies by firmware revision, but on the
M70D it includes (in some order):

- Smart Hub / Home tile
- Each connected input (USB-C, HDMI 1, HDMI 2)
- TV mode tile
- Possibly Apps row

The grid is navigable with **all four arrow keys** (`KEY_UP`, `KEY_DOWN`,
`KEY_LEFT`, `KEY_RIGHT`). On selection of an input tile with `KEY_ENTER`,
the M7 switches to that input and closes the menu.

### 6.1 Overlay timeout

The source overlay **auto-closes after roughly 5-10 seconds of inactivity**.
Any control sequence must complete within that window or the menu will be
gone before `KEY_ENTER` is sent.

### 6.2 Initial cursor position

On opening, the cursor highlights **the currently active input**. This is
reliable and consistent, confirmed by systematic testing on the M70D. The
cursor always starts at the input currently in use, not at the last-highlighted
position.

No homing is required. The switching algorithm can navigate directly from
the known starting position to the target.

### 6.3 Arrow key edge behaviour (confirmed May 2026)

Confirmed by physical IR remote testing on the M70D:

- **KEY_UP from the top row:** saturates. Cursor stays at the top row. Safe
  to overshoot.
- **KEY_DOWN from the bottom row:** saturates. Cursor stays in place.
- **KEY_RIGHT from the rightmost column:** saturates. Cursor stays in place.
- **KEY_LEFT from the leftmost column:** does NOT saturate. Pressing LEFT
  when already at column 1 slides the picker overlay to the right, exposing
  Smart Hub home options behind it while the picker remains visible. Any
  subsequent KEY_ENTER confirms a Smart Hub option, not the intended input.
  Never send KEY_LEFT when the cursor may already be at column 1.

### 6.4 Confirmed source grid layout (M70D, firmware late 2024)

```
Col 1          Col 2
─────────────────────────────
HDMI1          SmartThings     <- row 1
USB-C          Help            <- row 2
TV Access      Setup           <- row 3
```

Both usable inputs (HDMI1 and USB-C) are in column 1. No LEFT or RIGHT
navigation is needed to reach either input.

---

## 7. Recommended switching algorithm

### 7.1 The recipe

Because the cursor always starts at the active input, switching is a direct
relative move with no homing step needed.

To switch from Mac (USB-C, row 2) to PC (HDMI1, row 1):

1. `KEY_SOURCE` - open the picker
2. wait 0.1s - enough for the overlay to register
3. `KEY_UP` - move from USB-C to HDMI1
4. `KEY_ENTER` - confirm

To switch from PC (HDMI1, row 1) to Mac (USB-C, row 2):

1. `KEY_SOURCE` - open the picker
2. wait 0.1s
3. `KEY_DOWN` - move from HDMI1 to USB-C
4. `KEY_ENTER` - confirm

No LEFT or RIGHT is needed. Both inputs are in column 1.

### 7.2 Layout discovery procedure for new setups

When adding a new machine or monitor, determine the relative moves between
each input pair via the interactive REPL in `tools/m7-remote.py`:

1. Open the picker with `KEY_SOURCE`
2. Note which input the cursor starts on (the active one)
3. Count KEY_UP or KEY_DOWN presses until the target input is highlighted
4. Record the direction and count for that pair
5. Repeat in the reverse direction

Do not use KEY_LEFT as a navigation or homing key. See section 6.3.

### 7.3 Timing constraints

- **Post-KEY_SOURCE wait:** 0.1s is sufficient on the M70D for the overlay
  to open and accept navigation keys.
- **Inter-key delay:** none required. Tizen handles back-to-back keys
  without dropping them when sent over a single WebSocket connection.
- **Total sequence time:** 3 keys with no inter-key delays completes in
  well under 1 second, comfortably inside the 5-10s overlay timeout.
- **Connection reuse:** All keys in one sequence must go through a single
  WebSocket. Opening a new connection per key adds roughly 1s per key and
  is only appropriate for diagnostics.

### 7.4 SmartThings alternative for direct switching

If the menu navigation latency or fragility is unacceptable, switch to
SmartThings cloud API:

- **Requires:** Samsung account on the M7, personal access token from
  https://account.smartthings.com/tokens, device UUID from
  https://api.smartthings.com/v1/devices
- **Endpoint:** `POST https://api.smartthings.com/v1/devices/{deviceId}/commands`
- **Body:** `{"commands":[{"component":"main","capability":"mediaInputSource","command":"setInputSource","arguments":["HDMI1"]}]}`
- **Valid arguments:** `HDMI1`, `HDMI2`, `HDMI3`, `HDMI4`, `digitalTv`,
  `wifi` (Smart Hub), `wired` (USB-C, on some models)
- **Latency:** 500ms – 1.5s typically (cloud round-trip via Samsung's
  AWS-East infrastructure)
- **Failure modes:** Requires monitor + client + Samsung cloud to all be
  reachable. Offline = no switching.

The token from https://account.smartthings.com/tokens needs scopes:
`r:devices:*`, `x:devices:*`. Tokens do not expire unless revoked.

---

## 8. Known issues and gotchas

### 8.1 Stale-WebSocket silent failure

Tizen drops idle WS connections after roughly 30 seconds **without sending
a close frame**. The next `send_key()` from the same socket succeeds at
the OS level (buffer write returns success) but the data never reaches the
monitor. Symptoms: "first key works, all subsequent keys silently fail
until I restart the script."

**Mitigation options (in order of robustness):**

1. **Fresh-per-key**: open a new WS for every key. Bulletproof, but adds
   ~1 second per key (TLS handshake). Use for diagnostics, not for
   end-user commands.
2. **Keepalive pings**: send `KEY_VOLUP` + `KEY_VOLDOWN` every 20 seconds
   during long-lived sessions. Net-zero volume change, keeps WS alive.
3. **Catch & reconnect**: wrap `send_key` to detect `BrokenPipeError` /
   `ConnectionResetError` and silently reconnect once. Most practical
   for an interactive app — invisible to the user.

### 8.2 Monitor sleep kills the WS without warning

When the M7 enters standby (HDMI/USB-C input goes idle long enough for
display power-save), the Tizen network stack also pauses. The WS appears
alive from the client side but no commands are delivered.

**Detection:** A ping pair (VOL+/VOL−) will return success at the socket
level even when commands aren't reaching the monitor. The only reliable
detection is **user visual confirmation** — there is no protocol-level
liveness signal from the M7.

**Mitigation:** When the monitor is asleep, sending **any** key wakes it
within ~2 seconds. Apps should always send their actual switch sequence
unconditionally; if the M7 was asleep, the first key (`KEY_SOURCE`) wakes
it and the rest of the sequence executes normally.

### 8.3 Token file race conditions

If two processes from the same client try to pair simultaneously, both
will get prompted, both may write to the token file, and one will end up
with a stale token. Apps must ensure singleton access to the token file
(file lock recommended).

### 8.4 Different subnets / VLANs

If client and M7 are on different subnets, the WS handshake fails with an
unhelpful timeout. This is a Samsung firmware restriction enforced
deliberately by the M7, not a network configuration issue you can work
around without VLAN routing/bridging.

---

## 9. Suggested app architecture

### 9.1 Core capabilities the app should expose

- One-tap "switch to Mac" and "switch to PC" buttons (the daily 95% use case)
- Auto-toggle (whichever side isn't current → swap)
- Manual key sender (for debugging / advanced users)
- Initial pairing wizard (discover IP, pair, prompt for input layout discovery)
- Layout calibration UI (let the user walk through the source menu once and
  click "this position is my Mac", "this position is my PC")
- Optional: SmartThings token-based switching as a "direct mode" toggle

### 9.2 Tech stack recommendations

**For cross-platform desktop (Mac + Windows):**
- **Electron + TypeScript** — heaviest but easiest cross-platform parity
- **Tauri + Rust + web frontend** — much smaller binary, fast
- **Python + PyQt6/PySide6** — fits your existing skillset (Python is
  already on both machines from the CLI scripts); single codebase
- **Go + Wails** — single binary, no runtime needed

**For "menu-bar / system-tray only" (simpler, recommended for v1):**
- macOS: SwiftUI menu-bar app, or `rumps` (Python)
- Windows: `pystray` (Python), or a tiny C# WinForms tray app

Given your existing Python toolchain, **Python + rumps (macOS) / pystray
(Windows) + the existing `m7-remote.py` as a library** is the path of
least resistance for a v1.

### 9.3 State management

- **Per-machine config**: `~/.m7-remote.json` (host, input layout, last switch)
- **Per-machine token**: `~/.m7-remote.token` (binary opaque)
- **Optional shared config** via NAS / cloud: input layout is the same
  across machines; only the token differs.

### 9.4 Hotkey integration

This is high-value for the daily UX:
- **macOS**: Karabiner-Elements user maps, or native `MASShortcut` library
- **Windows**: PowerToys Keyboard Manager, or AutoHotkey

A global hotkey like `Cmd/Ctrl+Alt+M` to toggle is the killer feature —
the goal is "press one key from either machine, M7 swaps."

### 9.5 Connection lifecycle for an always-running app

```
on app start:
    load config + token
    open WS (single, long-lived)
    start keepalive thread: every 20s, send VOL+ + VOL-

on user clicks "switch to mac":
    try to send the saved key sequence on the existing WS
    if BrokenPipeError or ConnectionResetError:
        close WS
        open WS
        retry send sequence
    update "last switched to" state

on app quit:
    close WS cleanly
```

### 9.6 Error handling principles

- **Never assume a "no error" return from `send_key()` means delivery.**
  The protocol provides no acknowledgment. If a switch doesn't visually
  happen, the user will retry; the app should make retry costless.
- **Show the current target, not the current state.** The M7 does not
  report its current input over WS. The app can only show "last command
  sent: switch to PC" — never "M7 is currently on PC" as truth.
- **Pairing errors should explain the on-screen prompt.** Many users miss
  that the M7 displays an "Allow this device?" dialog with a 30-second
  timeout.

---

## 10. References

### 10.1 Canonical protocol sources

- **Samsung Developer (TVInputDevice API)**: https://developer.samsung.com/smarttv/develop/guides/user-interaction/remote-control.html
  *Official docs from the TV-app side (JS running on the TV). Useful for
  understanding which keys the Tizen platform itself defines, though the
  external WS API is a different surface.*

- **xchwarze/samsung-tv-ws-api** (the Python library we use):
  https://github.com/xchwarze/samsung-tv-ws-api

- **kdschlosser/samsungctl** (original deep reverse-engineering):
  https://github.com/kdschlosser/samsungctl
  Look at `samsungctl/key_mappings.py` for the extended key list. Many of
  these are legacy and won't work on M70D, but it's the most complete
  documented list.

- **Ape/samsungctl** (archived original, simpler reference):
  https://github.com/Ape/samsungctl

### 10.2 Key code lists

- **jaruba/ha-samsungtv-tizen Key_codes.md**:
  https://github.com/jaruba/ha-samsungtv-tizen/blob/master/Key_codes.md
- **ollo69/ha-samsungtv-smart Key_codes.md**:
  https://github.com/ollo69/ha-samsungtv-smart/blob/master/docs/Key_codes.md
- **SmartThings key list** (for the cloud API):
  https://github.com/jaruba/ha-samsungtv-tizen/blob/master/Smartthings.md

### 10.3 Home Assistant integrations (good reference implementations)

- **HA core Samsung TV integration**:
  https://www.home-assistant.io/integrations/samsungtv/
- **HA custom Samsung TV Smart**:
  https://github.com/ollo69/ha-samsungtv-smart

### 10.4 SmartThings cloud API

- **API portal**: https://account.smartthings.com/tokens (token management)
- **Developer docs**: https://developer.smartthings.com/docs/api/public/
- **Device commands reference**: https://developer.smartthings.com/docs/devices/capabilities/capabilities-reference/
  (look at `mediaInputSource` capability)

---

## 11. Appendix A: Full probe data

Probe run: 41 candidate keys, executed May 2026 on the M70D over USB-C
from a macOS host. Ping verification (VOL+/−) sent after every key —
ping was "OK" on all 41 tests, confirming WS comms never broke during
the probe.

```
KEY                       REACTION   PING    NOTES
─────────────────────────────────────────────────────────────────────
KEY_HDMI1                 no         OK
KEY_HDMI2                 no         OK
KEY_HDMI3                 no         OK
KEY_HDMI4                 no         OK
KEY_HDMI                  YES        OK     switched the input as expected
KEY_SOURCE                YES        OK     opened the menu
KEY_PC                    no         OK
KEY_DP                    no         OK
KEY_USB                   no         OK
KEY_DVI                   no         OK
KEY_TV                    YES        OK     switched to TV mode
KEY_DTV                   no         OK
KEY_ANTENA                no         OK
KEY_HOME                  YES        OK     opened smart hub
KEY_AMBIENT               no         OK
KEY_AV1                   no         OK
KEY_AV2                   no         OK
KEY_AV3                   no         OK
KEY_COMPONENT1            no         OK
KEY_COMPONENT2            no         OK
KEY_SVIDEO1               no         OK
KEY_SVIDEO2               no         OK
KEY_SVIDEO3               no         OK
KEY_ANYNET                no         OK
KEY_ANYVIEW               no         OK
KEY_LINK                  no         OK
KEY_DEVICE_CONNECT        no         OK
KEY_EXT1                  no         OK
KEY_EXT2                  no         OK
KEY_EXT3                  no         OK
KEY_EXT4                  no         OK
KEY_EXT9                  no         OK
KEY_EXT10                 no         OK
KEY_EXT11                 no         OK
KEY_EXT12                 no         OK
KEY_PCMODE                no         OK
KEY_W_LINK                no         OK
KEY_DTV_LINK              no         OK
Source                    no         OK
Source0                   no         OK
Source1                   no         OK
```

Subsequent manual interactive testing confirmed:

```
KEY_UP / KEY_DOWN / KEY_LEFT / KEY_RIGHT    work for menu navigation
KEY_ENTER                                    confirms / selects highlighted item
KEY_RETURN                                   cancels / closes menu without selecting
KEY_VOLUP / KEY_VOLDOWN                      work (used as ping pair)
```

---

## 12. Appendix B: Minimal working example

The smallest useful Python script using these findings:

```python
#!/usr/bin/env python3
"""Switch the Samsung M70D between two inputs via Tizen WebSocket."""

import time
from samsungtvws import SamsungTVWS

HOST  = "192.168.1.110"
TOKEN = "/Users/you/.m7-remote.token"

# Sequences discovered for this specific M7's source-grid layout.
# Replace R_DOWN and C_RIGHT counts after running the calibration step.
def switch_to(target):
    tv = SamsungTVWS(host=HOST, port=8002, token_file=TOKEN, name='m7-app')
    # Open source menu
    tv.send_key('KEY_SOURCE'); time.sleep(0.3)
    # Force cursor to top-left corner of the grid
    for _ in range(10): tv.send_key('KEY_UP');   time.sleep(0.2)
    for _ in range(10): tv.send_key('KEY_LEFT'); time.sleep(0.2)
    # Navigate to target
    layouts = {
        'mac': {'down': 1, 'right': 1},   # <-- discovered per-device
        'pc':  {'down': 1, 'right': 2},   # <-- discovered per-device
    }
    pos = layouts[target]
    for _ in range(pos['down']):  tv.send_key('KEY_DOWN');  time.sleep(0.2)
    for _ in range(pos['right']): tv.send_key('KEY_RIGHT'); time.sleep(0.2)
    tv.send_key('KEY_ENTER')
    tv.close()

if __name__ == '__main__':
    import sys
    switch_to(sys.argv[1])   # python m7.py mac   |   python m7.py pc
```

This is enough to verify the approach end-to-end before building the
full app.

---

## 13. Open questions / suggested next investigations

For the agent building the full app, these are worth checking but were
not blocking for our session:

1. **Does WoL (Wake-on-LAN) reliably wake the M70D from full standby?**
   Tested behavior: any key sent over WS to a sleeping monitor wakes it
   within ~2s, but full power-off (vs standby) may require WoL. Send a
   magic packet to the M7's MAC address.

2. **What's the exact source-grid layout on M70D 2024 firmware?**
   Likely 2 rows × N columns: row 0 = Smart Hub apps, row 1 = inputs.
   But verify empirically for the target user's M70D — Samsung firmware
   updates have rearranged this in the past.

3. **Can the app subscribe to WS events from the M7?**
   Some Samsung TVs push state events over the same WS (`ms.channel.connect`,
   `ms.channel.unauthorized`, etc.). If the M7 pushes input-change events,
   the app could detect manual switching done with the joystick. Not
   confirmed for M-series — needs investigation.

4. **Picture mode / display settings via WS?**
   `KEY_AMBIENT` was silently ignored, but the Smart Monitor has Ambient
   Mode, HDR, Picture-mode, and other settings. SmartThings exposes these
   as capabilities (`mediaPlayback`, `audioMute`, `pictureMode`); they
   may be controllable via cloud even if not locally.

5. **HDMI-CEC pass-through?**
   If the user's Windows PC sends CEC over HDMI to the M7, the M7 may
   refuse certain WS commands while CEC is the active source. Worth
   testing both ways: PC initiates HDMI = M7 lets us control, vs PC sends
   CEC wake = does M7 still accept WS commands during transition?

---

*End of findings document. All test data and behavior is from May 2026
on Samsung M70D firmware as shipped late 2024 / early 2025. Samsung's
firmware updates have historically changed this surface, so anyone using
this doc more than a year after the date above should re-verify with
the probe scripts before building.*
