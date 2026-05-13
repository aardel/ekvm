# eKVM Handoff

## What this project is

eKVM is a **software KVM coordinator**: switch **monitor inputs** (Samsung Tizen,
DDC/CI, manual) and (roadmap) **keyboard/mouse control** from one CLI, tray menu,
or hotkey across Mac and PC.

The first proven path is **Samsung Smart Monitor M7** over local **Tizen WebSocket**
key sequences. Multi-monitor and **DDC/CI** are supported where `monitorcontrol`
runs (Windows/Linux).

## Current state (May 2026)

| Area | Status |
|------|--------|
| Topology JSON, `ekvm` CLI, Samsung + DDC + manual | **Working** on reference desks |
| Phase 1 `calibrate` / `sequence-preview` | **Implemented** |
| Phase 2 multi-monitor `switch` | **Implemented** |
| Phase 3 **Rust agent** (`ekvm-input-agent`) | **Inject complete** — wire v1, TLS (PEM), HELLO + token, PING, VK down/up/tap, relative mouse move, mouse buttons. **Windows** `SendInput`; **macOS** CoreGraphics `CGEvent`; **Linux** uinput (evdev). `probe` reports `inject_backend`. |
| Phase 3 **Python director** (`ekvm director`) | **MVP** — **`pynput`** on **any OS** it supports (Windows, macOS, X11 Linux); forwards to `inputAgent` using **`InputAgentSession`**. Keyboard uses **Windows VK** mapping (best on a Windows director; Mac/Linux layout may differ for some keys). **Stop:** default **F12** |
| Phase 3 **Python** | Topology **`inputAgent`** → after monitors, **HELLO+PING** notify; `doctor` probes targets; **`InputAgentSession`** for wire sends |
| Phase 3 **`inputHandoff`** | Optional argv after monitors (migration / Barrier-style helpers) |
| Phase 4 multi-machine sync | **Not** implemented (only `localComputerId` / `whoami` groundwork) |
| Tray + global hotkey | Tray **partial**; in-app global hotkey **not** done |

## Repo layout (high level)

```
eKVM/
  ekvm/                         Python CLI package
    cli.py                      validate, doctor, whoami, switch, toggle, …
    config.py                   Topology + optional inputHandoff + inputAgent
    input_agent_client.py       Wire client (notify, doctor probe, InputAgentSession)
    director.py                 Cross-platform input director (pynput → peer agent)
    input_handoff.py            Post-switch argv hook
    backends/                   samsung_tizen, ddc_ci
  crates/ekvm-input-agent/      Rust peer (Windows inject today)
  examples/                     Topology JSON samples
  tools/                        Legacy M7 scripts, probes
  ROADMAP.md                    Phases and verification goals
  README.md                     Install, CLI, macOS notes, Phase 3 summary
```

## Rust input agent (quick reference)

Build (from repo root; needs Rust on PATH):

```bash
cargo build --release -p ekvm-input-agent
```

Windows binary: `target\release\ekvm-input-agent.exe` (not on PATH unless you
`cargo install --path crates/ekvm-input-agent`).

**Smoke test** (two terminals; **serve first**):

```bat
target\release\ekvm-input-agent.exe serve --bind 127.0.0.1:19735 --token SECRET
target\release\ekvm-input-agent.exe ping --token SECRET --peer pc 127.0.0.1:19735
target\release\ekvm-input-agent.exe inject-test --token SECRET --peer pc --mode down --vk 0x20
target\release\ekvm-input-agent.exe mouse-test --token SECRET --peer pc --dx 5 --dy -3
```

Cross-platform CI artifacts: `.github/workflows/ekvm-input-agent.yml`.

Wire constants and payloads: `crates/ekvm-input-agent/src/protocol.rs`.

## Python: `inputAgent` topology

Optional block — **after** automated monitor steps, **before** `inputHandoff`, the
CLI opens a TCP (or TLS) connection and runs **HELLO + PING** to the configured
host for the switched-to computer.

See **`examples/two-computers-input-agent-stub.json`**. Fields per target:
`host`, `port` (default 19735), `tls` (bool), optional `token`, optional `peerId`
(defaults to that computer’s id). Top-level `timeoutSeconds` caps the notify.

`ekvm doctor` also checks each configured target the same way.

Programmatic sends (HELLO or anonymous PING, then frames): **`InputAgentSession`**
in `ekvm/input_agent_client.py` (`send_key_vk_*`, `send_mouse_move_rel`,
`send_mouse_button`).

## Input director (`ekvm director`)

Runs on the machine that has the **physical** keyboard and mouse (any OS where
`pynput` works). Install **`pip install -e ".[director]"`**, then:

```bash
ekvm --config examples/two-computers-input-agent-stub.json director --to pc
```

Uses **`inputAgent.targets.pc`**. Set **`localComputerId`** on each machine’s copy
of the topology so it cannot match **`--to`** (guards against running the director
on the inject peer). Default **stop key: F12** (override with **`--stop-key escape`**).
Optional **`--grab`** tries to suppress local delivery (OS-dependent). If the peer
drops, director retries the session up to **3** times by default; tune with
**`--reconnect-attempts`** and **`--reconnect-delay`**, or use
**`--reconnect-attempts 0`** to fail immediately while debugging.

Preflight without grabbing keyboard/mouse or requiring `pynput` permissions:

```bash
ekvm --config examples/two-computers-input-agent-stub.json director --to pc --check
```

This validates the topology target and opens the `InputAgentSession` handshake,
then exits.

## How to run the Python CLI

```bash
pip install -e .
ekvm --config examples/samsung-m7-two-computers.json validate
ekvm --config examples/samsung-m7-two-computers.json doctor
ekvm --config examples/samsung-m7-two-computers.json switch pc
```

`switch` updates `<config>.ekvm-active` only after **monitors**, **inputAgent**
notify (if any), and **inputHandoff** (if any) all succeed for that invocation.

## Samsung M70D (reference desk)

Read **`M7_FINDINGS.md`**. Short version:

- Use **KEY_SOURCE** picker + **KEY_UP** / **KEY_DOWN** + **KEY_ENTER**; do **not**
  use **KEY_LEFT** from column 1 (exposes Smart Hub).
- DDC/CI on this panel over USB-C is not the switching path.

Working sequences (picker opens on current input):

**→ PC:** `KEY_SOURCE`, 100ms, `KEY_UP`, `KEY_ENTER`  
**→ Mac:** `KEY_SOURCE`, 100ms, `KEY_DOWN`, `KEY_ENTER`

## What is still not “product complete”

- **Mac ↔ PC round-trip on hardware** — inject is implemented on all three OSes;
  the remaining Phase 3 gate is verified end-to-end on a real desk.
- **Director VK mapping fidelity** — when the director runs on macOS, `pynput`
  yields macOS CGKeyCode values (not Windows VKs) for some keys, so the peer
  agent may mismap them. Extend `director.py` VK table or add scan-code wire
  messages for full non-Windows-director fidelity.
- **macOS inject permission** — agent must be in Accessibility list (System
  Settings → Privacy & Security → Accessibility). `CGEventPost` silently drops
  events without it.
- **Linux inject permission** — user must be in `input`/`uinput` group or run as
  root; `/dev/uinput` must be writable.
- **Phase 4** shared topology / elected coordinator / multi-host active state.
- **Phase 5** visual setup canvas.
- **Tray** global hotkey inside the app (OS-level shortcut to `ekvm toggle` works today).

## Suggested next steps when you’re back

1. On hardware: **`ekvm doctor`** and **`switch`** with your real topology; fix
   `inputAgent.host` to the PC LAN address from the Mac if you notify from Python.
2. **`ekvm director --to pc --check`**, then **`ekvm director --to pc`**: from the
   machine with the physical KB/mouse, after `pip install -e ".[director]"`, with
   **`ekvm-input-agent serve`** on the PC.
3. **Rebuild** the Rust agent after `git pull` (`cargo build --release -p ekvm-input-agent`);
   stop `serve` first on Windows so the `.exe` is not locked.
4. Read **`ROADMAP.md` Phase 3** for verification goals still open (Mac ↔ PC
   round-trip control without Synergy **process** requirement).
