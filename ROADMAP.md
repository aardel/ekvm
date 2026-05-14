# eKVM Roadmap

eKVM is a unified software KVM coordinator. The goal is to switch keyboard,
mouse, and monitor inputs together from one command, hotkey, or visual setup
model.

The project starts with the Samsung Smart Monitor M7 because it needs a local
Tizen WebSocket sequence instead of normal DDC/CI control. SmartThings support
is intentionally excluded from the first version.

## Product Vision

The user should be able to describe their physical desk setup visually:

- computers, laptops, or towers
- monitors
- keyboard and mouse
- cables between computers and monitors
- control paths such as Samsung Tizen, DDC/CI, or manual switching

That visual setup becomes the topology config. eKVM then knows which computer
should receive keyboard and mouse control, and which input each monitor must
switch to.

**Product direction (commercial):** the long-term shipping product is **one
eKVM stack**—topology, monitor automation (Tizen, DDC/CI, …), and **first-party**
keyboard/mouse routing—so customers get a single coordinated “desk KVM” without
bolting together separate monitor tools and separate Synergy-class apps.
**Open-licence software** (MIT, BSD, Apache, ISC, …) may be **vendored, linked, or
otherwise embedded** in that stack when license terms, security review, and
ongoing maintenance fit—customers install **eKVM**, not a grab bag of unrelated
products. Copyleft (e.g. GPL) needs an explicit compatibility decision before
embedding. Other projects remain **reference** for protocols, edge cases, and
permission pitfalls even when we do not ship their code.

Example user action:

1. User presses a hotkey or chooses "Switch to PC".
2. eKVM routes keyboard and mouse control to the PC.
3. eKVM switches each monitor to the correct PC input.
4. eKVM updates shared state across all participating machines.

## Design Principles

- Topology first, switching second.
- Keep monitor control backend-specific.
- Do not assume every monitor supports the same protocol.
- Do not claim true current monitor state unless the backend can prove it.
- Prefer "last command sent" or "controlling target" language.
- Keep SmartThings optional and out of the local-first v0.
- Make Samsung M7 source-menu navigation configurable by user-defined key
  sequences.
- **Input:** ship a native eKVM input transport and per-OS inject/capture; do
  not depend on Synergy, Barrier, or Deskflow in the finished product (optional
  `inputHandoff` may remain for migration or power users).

## Phase 0: Local Samsung M7 Prototype

Status: complete on reference hardware (local Tizen switching proven).

Scope:

- Define a plain JSON topology config.
- Model computers, monitors, keyboard, and mouse.
- Add a Samsung Tizen WebSocket backend.
- Allow each Samsung input to be configured as a key sequence.
- Add CLI commands:
  - `validate`
  - `send-key`
  - `switch <computer_id>`
- Print expanded command previews before sending keys for debugging.

Current Samsung sequence shape:

Switch to PC (HDMI1) from Mac (USB-C):
```json
[
  { "key": "KEY_SOURCE", "delayMs": 100 },
  { "key": "KEY_UP" },
  { "key": "KEY_ENTER" }
]
```

Switch to Mac (USB-C) from PC (HDMI1):
```json
[
  { "key": "KEY_SOURCE", "delayMs": 100 },
  { "key": "KEY_DOWN" },
  { "key": "KEY_ENTER" }
]
```

Why this works:

The source picker always opens with the cursor on the currently active input.
Both inputs (HDMI1 and USB-C) are adjacent in column 1 of the picker grid,
so one UP or DOWN press moves directly between them. No homing is needed.

KEY_LEFT must never be used in the source picker. From column 1 it slides
the overlay sideways to expose Smart Hub, causing ENTER to land on Smart Hub
instead of the intended input.

Verification:

- `send-key samsung-m7 KEY_SOURCE` opens the source picker.
- `switch mac` always lands on the Mac input.
- `switch pc` always lands on the PC input.

## Phase 1: Samsung Calibration Flow

Status: in progress (interactive `ekvm calibrate` and `ekvm sequence-preview` implemented).

Goal:

Stop editing JSON manually for Samsung input sequences.

Features:

- Interactive command to record a target input sequence.
- User chooses monitor and target computer.
- eKVM opens the source picker.
- User steps through commands while watching the monitor.
- eKVM saves the sequence to config.
- Starting position is always the active input (no anchor needed).
- User counts UP or DOWN presses to reach the target input from the current one.

Possible commands:

- `ekvm calibrate samsung-m7 mac`
- `ekvm calibrate samsung-m7 pc`
- `ekvm sequence-preview samsung-m7 pc`

Verification:

- Reopening the menu from any previous selected input still reaches the correct
  target.
- Calibration output is visible and editable in config.

## Phase 2: Multi-Monitor Topology

Status: in progress (multiple monitors, per-monitor mappings, `manual` and
`ddc-ci` on Windows/Linux via monitorcontrol; `switch` walks the full monitor list).

Goal:

Support realistic setups with up to four monitors per computer.

Features:

- Multiple monitors in one topology.
- Per-monitor input mappings for each computer.
- Switch all relevant monitors when changing active computer.
- Allow unsupported monitors to be marked manual.

Monitor backend types:

- `samsung-tizen`
- `ddc-ci`
- `manual`
- future: `hardware-switch`
- future: `cec`

Example:

- Samsung M7:
  - Mac via USB-C
  - PC via HDMI 1
- Dell monitor:
  - Mac via HDMI
  - PC via DisplayPort

Verification:

- `ekvm switch pc` switches every configured monitor to the PC input.
- Monitors without mappings are skipped with a clear message.
- Unsupported/manual monitors do not block keyboard and mouse handoff.

## Phase 3: Native Keyboard And Mouse Plane

Status: **transport and inject path implemented, Mac virtual HID in progress** - Windows (`SendInput`), macOS (`macos_coregraphics` fallback plus `macos_virtual_hid` helper path), and Linux (uinput via `evdev`) inject backends exist in the Rust agent; wire v1, optional TLS (PEM). Python director (`pynput`, any OS) streams keyboard/mouse to the agent. **Chosen product direction:** Windows PC with physical keyboard/mouse controls the Mac through an eKVM-owned DriverKit virtual HID receiver. **Pending:** build/test the Mac helper on macOS, verified Windows-PC-controller -> Mac round trip on hardware, clipboard, installer packaging.

Goal:
**One eKVM-controlled experience:** the same `switch` / hotkey / tray action that
drives monitor inputs also moves **control** (keyboard and mouse) to the target
computer, with no required third-party sharing daemon.

Architecture (target):

- **Director** (the machine where the user invokes `switch`, or a designated
  always-on agent): reads topology, runs monitor backends, tracks active target,
  owns the decision to hand off control.
- **Peers:** lightweight **eKVM agents** on each computer in the topology:
  register with the director, receive **injected** pointer/keyboard events when
  they are the active target, and **capture** when they are the source (exact
  split of capture vs director-forwarding is an implementation detail; MVP can
  be “director captures when it has physical KB/M and forwards to active peer”).
- **Wire protocol:** versioned, authenticated (TLS or noise-like framing + device
  pairing), LAN-first; later optional WAN with explicit security review.
- **OS modules:** Windows (`SendInput` / low-level hooks where appropriate),
  macOS (DriverKit virtual HID as target backend, Quartz `CGEvent` as fallback),
  Linux (`evdev` / `uinput` where permissions allow). Study Deskflow/Barrier/
  Synergy **source** for edge cases, not as a linked runtime.

MVP scope (sellable v1 slice, suggest in order):

1. Two computers, same subnet, **no clipboard** (add later).
2. Relative mouse + keyboard events; absolute pointer optional.
3. Clean failure when a peer drops; director never writes “success” state if
   input attach failed (align with existing `.ekvm-active` rules where useful).
4. Installer story: one product name, agents + CLI + tray from one lineage.

Explicitly out of scope for first native slice (revisit later):

- Full gaming-grade low-latency parity with mature forks.
- Cross-WAN without a VPN story.
- Replacing hardware USB KVMs for every edge case.
- Requiring a Linux USB gadget bridge for the normal Mac/PC desk.

**Interim bridge:** topology `inputHandoff` remains documented so early desks
can call Synergy helpers until native agents ship; remove or demote once native
path covers Mac + Windows (minimum).

**Virtual HID track:** VirtualHere proved the right user experience, but the
shipping direction is open-source/owned code. The Mac receiver should use a
DriverKit virtual HID device; the current reference snapshot is
`third_party/karabiner-driverkit-virtualhiddevice` and the integration notes live
in `docs/macos-virtual-hid-driverkit-research.md`. Generic USB/IP for other USB
peripherals remains later research because the maintained macOS virtual USB
client side is the hard missing piece.

### Developing the Rust agent

Prerequisites: install [Rust](https://rustup.rs/) (`rustup` + `cargo`) on the
machine where you build.

From the **repository root**:

```bash
cargo test -p ekvm-input-agent
cargo build --release -p ekvm-input-agent
```

Binary path:

- Windows: `target\release\ekvm-input-agent.exe`
- macOS / Linux: `target/release/ekvm-input-agent`

(On Windows, use `target\\release\\ekvm-input-agent.exe` instead of `./target/release/...`.)

**Getting a macOS (or Linux) build from your Windows laptop:** you cannot link a
macOS binary on Windows without Apple’s SDK. Push the repo to GitHub and use the
workflow **`.github/workflows/ekvm-input-agent.yml`**: each run uploads three
**Artifacts** (Windows `.exe`, macOS **Apple Silicon** `aarch64`, Linux `x86_64`).
Intel-only Macs need a local `cargo build` on that machine or an extra CI job.

Smoke test **anonymous** (no token; two terminals, from repo root after `cargo build --release`):

```bash
# terminal A — dev mode (no token)
./target/release/ekvm-input-agent serve --bind 127.0.0.1:19735

# terminal B
./target/release/ekvm-input-agent ping 127.0.0.1:19735
```

Smoke test **with shared token** (HELLO + PING path):

```bash
# terminal A
EKVM_INPUT_AGENT_TOKEN=mysecret ./target/release/ekvm-input-agent serve --bind 127.0.0.1:19735

# terminal B
./target/release/ekvm-input-agent ping --token mysecret --peer pc 127.0.0.1:19735
```

Wire format lives in `crates/ekvm-input-agent/src/protocol.rs`.

**Implemented in repo today**

- `serve` / `ping` / `probe`; token + **HELLO** path; anonymous first-frame **PING** or **HELLO**.
- `inject-test` (`--mode tap|down|up`, `--vk`); `mouse-test` (`--dx`/`--dy` or `--button` + `--down`/`--up`).
- Message types (v1): PING/PONG, HELLO/HELLO_OK, `MSG_TEST_VK` (10), `MSG_KEY_VK_DOWN` (11), `MSG_KEY_VK_UP` (12), `MSG_MOUSE_MOVE_REL` (20), `MSG_MOUSE_BUTTON` (21).
- Python: topology `inputAgent`, post-`switch` notify, `doctor` probe, `InputAgentSession`, **`ekvm director`** (`pynput`, any supported host OS), and **`ekvm director --check`** preflight.
- **Inject backends:** Windows `SendInput`; macOS `macos_coregraphics` fallback or `macos_virtual_hid` helper path; Linux `uinput` (evdev).
- `probe` output now includes `inject_backend` and `inject_backends_available`.
- **macOS virtual HID helper scaffold:** `drivers/macos/virtual-hid-helper` wraps the Karabiner DriverKit virtual HID service client behind a tiny stdio protocol (`PING`, `KEY`, `REL`, `BTN`, `QUIT`).

**Permission requirements for inject**

- **macOS CoreGraphics fallback:** the agent process must be trusted for Accessibility input monitoring: System Settings > Privacy & Security > Accessibility > add Terminal or the agent binary directly. `CGEventPost` silently drops events without this permission; no error is returned.
- **macOS virtual HID:** build `drivers/macos/virtual-hid-helper` on the Mac, set `EKVM_MACOS_INJECT_BACKEND=virtual-hid`, and set `EKVM_MACOS_VIRTUAL_HID_HELPER` to the built helper path.
- **Linux:** `/dev/uinput` must be writable. Add the user to the `input` or `uinput` group (`sudo usermod -aG uinput $USER`, then re-login), or run the agent as root. The virtual `ekvm-input-agent` device appears in `/dev/input/` after first inject.

**Still open for Phase 3 done on the roadmap**

- Windows PC -> Mac round trip verified on reference hardware with monitors + input in one action.
- Build and test the Mac virtual HID helper on macOS with Xcode/XcodeGen and the Karabiner DriverKit package/daemon active.
- Director VK mapping from non-Windows hosts (macOS `pynput` sends macOS key codes as "VK" - extend mapping or add scan-code/HID-usage wire messages for full fidelity).
- Clipboard sync (future).

Verification:

- One eKVM command moves **monitors and input** with no mandatory Synergy process.
- Windows PC -> Mac round trip works on reference desk.
- Lost peer: clear error, topology state remains consistent.

## Phase 4: Local Agents And Config Sync

Status: started (optional topology `localComputerId` and CLI `whoami`; agents,
peer sync, and shared active state are not implemented yet).

Goal:

Run eKVM on every participating computer.

Features:

- Machine identity:
  - `mac`
  - `pc`
  - `linux-box`
- Shared topology config.
- Peer discovery or manual peer IP configuration.
- Local command API for each agent.
- One active target state shared between machines.

Sync options to evaluate:

- local peer-to-peer sync
- shared file sync
- one elected coordinator
- small local coordinator service

Rules:

- Each machine keeps its own local secrets and tokens.
- Samsung token files remain per-machine.
- Shared topology should not include private access tokens.

Verification:

- All machines agree on the same topology.
- A switch started on any machine updates all agents.
- Token files are not copied between machines accidentally.

## Phase 5: Visual Setup Canvas

Goal:

Make setup visual instead of JSON-first.

Canvas objects:

- monitor icon
- desktop/tower icon
- laptop icon
- keyboard icon
- mouse icon
- cable/connection lines

Canvas behavior:

- User drags devices onto a canvas.
- User connects keyboard/mouse to a computer.
- User connects computers to monitor ports.
- User chooses monitor control backend.
- eKVM generates topology config from the canvas.

Questions the canvas should answer:

1. Where are the keyboard and mouse attached?
2. Which computer should receive control next?
3. For every monitor, which input belongs to that computer?

Verification:

- Canvas can generate the same config currently written by hand.
- Editing the canvas updates the config.
- Importing an existing config recreates the visual topology.

## Phase 6: Tray App And Hotkeys

Status: in progress (system tray via `ekvm tray` / `ekvm-tray` with Toggle,
per-computer Switch, Status; actions logged under `~/.config/ekvm/tray.log`).
Global hotkey, Calibrate/Settings menu items, and richer status UI are still out
of scope for this slice.

Goal:

Make daily switching fast and invisible.

Features:

- System tray or menu-bar app.
- Global hotkey.
- Menu items:
  - Switch to Mac
  - Switch to PC
  - Toggle
  - Calibrate
  - Settings
- Status display:
  - controlling Mac
  - controlling PC
  - last switch failed

Cross-platform considerations:

- macOS accessibility permissions.
- Windows input injection and possible admin/UAC boundaries.
- Linux X11 vs Wayland limitations.
- Startup at login.

Verification:

- One hotkey switches control and monitors.
- Tray state updates after switches.
- Errors are visible and actionable.

## Phase 7: Sleep, Wake, And Reliability

Goal:

Handle real desk behavior.

Features:

- Optional sleep prevention on active or controlling machines.
- Wake-on-LAN investigation.
- Retry monitor switching when a display wakes slowly.
- Clear handling for offline peers.
- Clear handling for monitor not reachable.

Samsung M7 notes:

- A key can wake the monitor from standby.
- The Tizen WebSocket may appear alive even if commands are not delivered.
- The app should make retry cheap and visible.

Verification:

- Switching works after idle.
- Switching from sleep either succeeds or reports exactly what failed.
- Repeated retries do not corrupt the active target state.

## Later Ideas

- DDC/CI backend for normal monitors.
- HDMI matrix or USB switch hardware backend.
- SmartThings direct mode as an optional cloud backend.
- Clipboard sync (native input plane).
- Per-app profiles.
- Per-monitor layout presets.
- Import/export topology profiles.
- Setup diagnostics and capability probing.

## Current Next Step

Phase 1 and Phase 2 foundations are in the CLI; validate them on your desk, then
extend the topology as hardware grows.

Immediate tasks:

1. Run `ekvm sequence-preview <monitor> <computer>` before switching to confirm
   the expanded key list matches intent (no surprise keys such as `KEY_HOME`).
2. Run `ekvm calibrate <monitor> <computer>` when the menu layout changes or a
   new input mapping is added (requires an existing stub `inputs` entry in JSON).
3. List every physical display in the topology (see `examples/m7-and-manual-second.json`);
   use backend `manual` with clear labels when no automation exists yet.
4. On Windows or Linux, use backend `ddc-ci` with `inputSource` names from
   `monitorcontrol.InputSource` when the display supports DDC/CI (install `pip install -e ".[ddc]"`).
   On macOS, keep DDC displays on `manual` or external tools until a native backend exists.
   Curated reference URLs and findings: `docs/references/README.md` (see macOS display notes there).
5. **Phase 3:** run `ekvm-input-agent serve` on the Windows peer, point topology
   `inputAgent.targets.<pc>` at that host, use `ekvm doctor`, **`ekvm director
   --to pc --check`**, and `inject-test` / `mouse-test` / **`ekvm director --to
   pc`** (after `pip install -e ".[director]"`) from the Mac or another machine
   to stream input; tighten VK mapping / peer inject for non-Windows directors as
   needed.
6. Build the Mac virtual HID proof from
   `docs/macos-virtual-hid-driverkit-research.md` so Windows physical
   keyboard/mouse can control the Mac without VirtualHere or a hardware bridge.
7. Add global hotkeys bound to `ekvm toggle` (see Phase 6) as UX polish once
   monitor + input switching are trustworthy.
