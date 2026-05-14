# eKVM Handoff

## What this project is

eKVM is a **software KVM coordinator**: switch **monitor inputs** (Samsung Tizen,
DDC/CI, manual) and **keyboard/mouse control** from one CLI, tray menu, or hotkey
across Mac and PC.

The first proven monitor path is **Samsung Smart Monitor M7** over local **Tizen
WebSocket** key sequences. Multi-monitor and **DDC/CI** are supported where
`monitorcontrol` runs (Windows/Linux).

The current input product path is **software-only virtual HID on macOS**:
Windows PC owns the physical keyboard/mouse, eKVM forwards input over LAN, and
the Mac receives it through a DriverKit virtual keyboard/mouse. No Linux bridge
device or hardware KVM should be required for the normal Mac/PC desk.

## Current state (May 2026)

| Area | Status |
|------|--------|
| Topology JSON, `ekvm` CLI, Samsung + DDC + manual | **Working** on reference desks |
| Phase 1 `calibrate` / `sequence-preview` | **Implemented** |
| Phase 2 multi-monitor `switch` | **Implemented** |
| Phase 3 **Rust agent** (`ekvm-input-agent`) | **Transport + inject working** - wire v1, TLS (PEM), HELLO + token, PING, VK down/up/tap, relative mouse move, mouse buttons. **Windows** `SendInput`; **macOS** selectable `macos_coregraphics` fallback or `macos_virtual_hid`; **Linux** uinput (evdev). `probe` reports `inject_backend` and `inject_backends_available`. |
| Phase 3 **Mac virtual HID path** | **Chosen product path** - reference source in `third_party/karabiner-driverkit-virtualhiddevice`, helper scaffold in `drivers/macos/virtual-hid-helper`, plan in `docs/macos-virtual-hid-driverkit-research.md`. |
| Phase 3 **Python director** (`ekvm director`) | **MVP** - first real desk target is Windows PC with physical keyboard/mouse controlling Mac. `pynput` captures locally and forwards to `inputAgent` using **`InputAgentSession`**. **Stop:** default **F12**. |
| Phase 3 **Python** | Topology **`inputAgent`** -> after monitors, **HELLO+PING** notify; `doctor` probes targets; **`InputAgentSession`** for wire sends. |
| Phase 3 **`inputHandoff`** | Optional legacy/migration argv after monitors. Not the main product path. |
| Phase 4 multi-machine sync | **Not** implemented (only `localComputerId` / `whoami` groundwork). |
| Tray + global hotkey | Tray **partial**; in-app global hotkey **not** done. |

## Repo layout (high level)

```text
eKVM/
  ekvm/                         Python CLI package
    cli.py                      validate, doctor, whoami, switch, toggle, ...
    config.py                   topology + optional inputHandoff + inputAgent
    input_agent_client.py       wire client (notify, doctor probe, InputAgentSession)
    director.py                 input director (pynput -> peer agent)
    input_handoff.py            post-switch legacy argv hook
    backends/                   samsung_tizen, ddc_ci
  crates/ekvm-input-agent/      Rust peer (Windows/macOS/Linux inject backends)
  drivers/macos/                Mac DriverKit virtual HID helper scaffold
  third_party/                  source snapshots used for driver/protocol research
  examples/                     topology JSON samples
  tools/                        legacy M7 scripts, probes
  ROADMAP.md                    phases and verification goals
  README.md                     install, CLI, macOS notes, Phase 3 summary
```

## Rust input agent

Build from the repo root:

```bash
cargo build --release -p ekvm-input-agent
```

Windows binary:

```bat
target\release\ekvm-input-agent.exe
```

Smoke test on Windows:

```bat
target\release\ekvm-input-agent.exe serve --bind 127.0.0.1:19735 --token SECRET
target\release\ekvm-input-agent.exe ping --token SECRET --peer pc 127.0.0.1:19735
target\release\ekvm-input-agent.exe inject-test --token SECRET --peer pc --mode down --vk 0x20
target\release\ekvm-input-agent.exe mouse-test --token SECRET --peer pc --dx 5 --dy -3
```

On macOS, the intended product direction is virtual HID:

```bash
export EKVM_MACOS_INJECT_BACKEND=virtual-hid
export EKVM_MACOS_VIRTUAL_HID_HELPER="$PWD/drivers/macos/virtual-hid-helper/build/Release/ekvm-virtual-hid-helper"
./target/release/ekvm-input-agent serve --bind 0.0.0.0:19735 --token SECRET
```

If `EKVM_MACOS_INJECT_BACKEND` is unset, macOS uses the CoreGraphics fallback.
That is useful for smoke tests, but the intended shipping receiver is DriverKit
virtual HID.

## Python inputAgent topology

Optional block: **after** automated monitor steps, **before** `inputHandoff`, the
CLI opens a TCP or TLS connection and runs **HELLO + PING** to the configured
host for the switched-to computer.

See `examples/two-computers-input-agent-stub.json`. Fields per target:
`host`, `port` (default 19735), `tls` (bool), optional `token`, optional `peerId`
(defaults to that computer's id). Top-level `timeoutSeconds` caps the notify.

`ekvm doctor` also checks each configured target the same way.

Programmatic sends live in `InputAgentSession` in
`ekvm/input_agent_client.py`: `send_key_vk_*`, `send_mouse_move_rel`, and
`send_mouse_button`.

## Input director

Runs on the machine that has the **physical** keyboard and mouse. For the current
desk, that is Windows:

```bash
ekvm --config examples/two-computers-input-agent-stub.json director --to mac --check
ekvm --config examples/two-computers-input-agent-stub.json director --to mac
```

Set `localComputerId` on each machine's copy of the topology so it cannot match
`--to` (guards against running the director on the inject peer). Default stop key
is **F12**. Optional `--grab` tries to suppress local delivery where the OS allows
it. If the peer drops, director retries the session up to **3** times by default.

## Samsung M70D reference desk

Read `M7_FINDINGS.md`. Short version:

- Use **KEY_SOURCE** picker + **KEY_UP** / **KEY_DOWN** + **KEY_ENTER**.
- Do **not** use **KEY_LEFT** from column 1 because it exposes Smart Hub.
- DDC/CI on this panel over USB-C is not the switching path.

Working sequences, assuming the picker opens on the current input:

**To PC:** `KEY_SOURCE`, 100ms, `KEY_UP`, `KEY_ENTER`
**To Mac:** `KEY_SOURCE`, 100ms, `KEY_DOWN`, `KEY_ENTER`

## What is still not product complete

- **Windows PC -> Mac round-trip on hardware** is the first real validation
  target.
- **Mac virtual HID helper build/test** must happen on macOS with Xcode/XcodeGen
  and the Karabiner DriverKit package/daemon active.
- **Director VK mapping fidelity** is best with Windows as director today.
  Mac/Linux directors may need scan-code or HID-usage wire messages later.
- **CoreGraphics fallback permission** still requires Accessibility approval:
  System Settings > Privacy & Security > Accessibility.
- **Linux inject permission** requires writable `/dev/uinput`.
- **Phase 4** shared topology / elected coordinator / multi-host active state.
- **Phase 5** visual setup canvas.
- **Tray** global hotkey inside the app.

## Suggested next steps

1. On the Mac, build and probe `drivers/macos/virtual-hid-helper`.
2. On the Mac, run `ekvm-input-agent serve` with `EKVM_MACOS_INJECT_BACKEND=virtual-hid`.
3. On Windows, run `ekvm director --to mac --check`, then `ekvm director --to mac`.
4. Keep VirtualHere as proof/reference only. Do not reintroduce the Linux bridge
   as a normal requirement.
