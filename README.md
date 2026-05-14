# eKVM

eKVM coordinates **software KVM**: one desk, multiple computers, multiple
displays—switch **monitor inputs** (Samsung Tizen, DDC/CI, manual) from the CLI
or tray, with a roadmap toward **built-in** keyboard and mouse routing in the
same product (no dependency on Synergy-class apps in the shipping design).

Today’s repo focuses on a proven **Samsung Smart Monitor M7** path (local Tizen
WebSocket) plus multi-monitor and DDC. SmartThings cloud support stays out of
scope for early versions.

## Current Scope

- JSON topology config for computers, monitors, keyboard, and mouse.
- Samsung Tizen monitor backend plus `manual` (reminder-only) and `ddc-ci`
  (Windows/Linux via optional [monitorcontrol](https://pypi.org/project/monitorcontrol/))
  for multi-monitor topologies.
- User-defined monitor input sequences for Samsung; per-computer `inputSource` for DDC.
- CLI commands to validate config, **doctor** (Samsung WebSocket + DDC enumeration), **whoami**
  (host + optional `localComputerId`), send one key, switch monitors, toggle between
  mapped computers, show active state, preview sequences, calibrate Samsung steps,
  and optionally a system tray (`tray`, requires `pip install -e ".[tray]"`). DDC needs
  `pip install -e ".[ddc]"`.

- **Rust input agent (Phase 3):** `crates/ekvm-input-agent` - wire v1 over TCP or
  optional TLS (PEM). Shared token: **HELLO** then session messages; without a token,
  anonymous dev mode (first frame **PING** or **HELLO**). Inject on all three
  platforms: **Windows** `SendInput`, **macOS** selectable CoreGraphics
  fallback or DriverKit virtual HID helper, **Linux** uinput/evdev (requires
  writable `/dev/uinput`). Messages: virtual-key tap / down / up (`MSG_TEST_VK`,
  `MSG_KEY_VK_DOWN`, `MSG_KEY_VK_UP`), relative mouse move and buttons
  (`MSG_MOUSE_MOVE_REL`, `MSG_MOUSE_BUTTON`). CLI: `serve`, `ping`, `probe`
  (prints `inject_backend` and `inject_backends_available`), `inject-test` (`--mode tap|down|up`), `mouse-test`
  (`--dx`/`--dy` or `--button` with `--down`/`--up`). Payload layout:
  `crates/ekvm-input-agent/src/protocol.rs`. Requires [Rust](https://rustup.rs/)
  (`cargo`). See `ROADMAP.md` Phase 3.

- **Python ↔ agent:** optional topology **`inputAgent`** — after monitors switch,
  `ekvm switch` notifies the target computer’s agent (**HELLO + PING**); `doctor`
  probes those endpoints. Use `examples/two-computers-input-agent-stub.json` as a
  template. Module **`ekvm.input_agent_client`** exposes **`InputAgentSession`**
  for wire sends.

- **Python input director:** **`ekvm director --to <computer_id>`** forwards this
  machine’s keyboard and mouse to that computer’s **`inputAgent`** peer via
  **`pynput`** (install **`pip install -e ".[director]"`**). Works on **Windows,
  macOS, or Linux (X11)** where `pynput` can listen; peer inject today is **Windows
  VK**-oriented. Run **`ekvm director --to <computer_id> --check`** first to verify
  topology + agent handshake without capturing input. Stop with **F12** by default
  (`--stop-key`). Optional **`--grab`**. If the peer drops, director retries the
  connection up to **3** times by default (`--reconnect-attempts`, `--reconnect-delay`).

- **Mac virtual HID direction:** the chosen product path is a software-only
  VirtualHere-like receiver for macOS using a DriverKit virtual keyboard/mouse,
  based on open-source research in
  `third_party/karabiner-driverkit-virtualhiddevice`. This is different from the
  optional Linux HID gadget bridge idea: no extra bridge hardware should be
  required for the Mac receiver. `ekvm-input-agent probe` now reports both the
  selected backend and available backends; on macOS,
  `EKVM_MACOS_INJECT_BACKEND=virtual-hid` selects the DriverKit helper path.
  See `docs/macos-virtual-hid-driverkit-research.md`.

- Phase 3 **interim bridge**: optional **`inputHandoff`** runs a per-computer
  argv after monitor switching (e.g. Synergy helpers during migration). See
  `examples/phase3-input-handoff-windows-echo.json`. **End state:** native eKVM
  input agents and protocol—see **`ROADMAP.md` → Phase 3**.

The topology already models where keyboard and mouse are **attached**; the
native input plane will consume that for real routing.

## Multi-monitor topologies

Add one JSON object per physical display under `monitors`. `ekvm switch` walks
that list in file order: it runs Samsung key sequences where configured, sets
DDC inputs via `monitorcontrol` for `ddc-ci` monitors (Windows/Linux), and prints
reminders for `manual` monitors. See `examples/m7-and-manual-second.json`, `examples/ddc-ci-dual-pc.json` (one DDC display),
`examples/ddc-ci-two-monitors-two-computers.json` (two DDC displays), and
`examples/samsung-m7-plus-dell-ddc-hdmi.json` (Samsung M7 + second display over DDC/CI).
Adjust `monitorIndex` and `inputSource` to match your desk.

### DDC/CI (`ddc-ci`)

Install the extra dependency (not required for Samsung-only configs):

```bash
python -m pip install -e ".[ddc]"
```

Each computer mapped on that monitor uses **`inputSource`** (a string such as
`DP1`, `HDMI1`, `USB_C`; names follow `monitorcontrol.InputSource` and must match
what your panel exposes over DDC/CI). Optional **`backendConfig.monitorIndex`**
selects which enumerated display to drive (default `0`). **macOS:** the current
stack uses `monitorcontrol`, which does not support Darwin; use `manual` or
another tool (for example `ddcctl`) until eKVM grows a macOS-native path.
For curated third-party notes (macOS display tooling, Windows virtual displays, etc.), see **`docs/references/README.md`**.

### Keyboard / mouse (Phase 3)

**Product path:** first-party eKVM capture/inject and agents (see `ROADMAP.md`).
The current direction is Windows PC with the physical keyboard/mouse controlling
Mac through the eKVM wire protocol and a macOS DriverKit virtual HID receiver.
CoreGraphics remains a macOS fallback for smoke tests.

You can combine optional **`inputAgent`** (native TCP/TLS notify + wire inject)
with optional **`inputHandoff`** (legacy argv subprocess migration hook) on the
same `ekvm switch` / `toggle` invocation:

**`inputHandoff`** runs **after** automated monitor steps (and after **`inputAgent`**
when present):

```json
"inputHandoff": {
  "timeoutSeconds": 10,
  "commands": {
    "pc": ["C:\\Tools\\focus-pc.exe"],
    "mac": ["/usr/local/bin/focus-mac.sh"]
  }
}
```

- **`commands`**: maps each **`computers[].id`** to a JSON array of strings
  (argv). The first element must be an executable path or name on **`PATH`**.
  No shell is used (`shell=False`).
- **`timeoutSeconds`**: optional; default **30** seconds per subprocess.
- **Placeholders** in each string: `{computerId}`, `{computerName}`,
  `{localComputerId}` (empty when `localComputerId` is unset).

If the handoff process exits non-zero or times out, **monitors stay switched**
but the **`.ekvm-active` sidecar is not updated** (so `toggle` does not assume
the handoff succeeded). Fix the script or rerun `switch` after debugging.

**Native agent notify (Phase 3):** optional top-level **`inputAgent`** runs after
automated monitor steps and **before** `inputHandoff`. If the TCP/TLS ping fails,
the sidecar is **not** updated (same rule as handoff). Example:
`examples/two-computers-input-agent-stub.json`.

```json
"inputAgent": {
  "timeoutSeconds": 5,
  "targets": {
    "pc": { "host": "192.168.1.10", "port": 19735, "tls": false, "token": "SECRET" }
  }
}
```

Windows smoke test (prints only; replace argv with your migration helper if needed):

```bash
ekvm --config examples/phase3-input-handoff-windows-echo.json switch pc --dry-run
```

## Samsung M7 Sequence Model

Each target input is configured as a list of key steps. For example:

```json
[
  { "key": "KEY_SOURCE", "delayMs": 100 },
  { "key": "KEY_DOWN" },
  { "key": "KEY_ENTER" }
]
```

This matches the local-control approach discovered for the M7: open the source
menu, move through the menu, and confirm the selected input.

## Try The Prototype

Install the package in editable mode:

```bash
python -m pip install -e .
```

Validate the example config:

```bash
ekvm --config examples/samsung-m7-two-computers.json validate
ekvm --config examples/samsung-m7-two-computers.json doctor
```

`doctor` opens a WebSocket to each `samsung-tizen` monitor (no keys sent), prints
OK/FAIL, and notes whether the token file exists. For each `ddc-ci` monitor it
tries to enumerate displays with `monitorcontrol` (counts OK, or prints why it
cannot). For each **`inputAgent`** target it attempts **HELLO + PING** (or
anonymous PING) with a short timeout. `manual` monitors are listed as skipped.
Exit code 1 if any Samsung probe, DDC probe, or input-agent probe fails.

**Machine identity (Phase 4 groundwork):** optional top-level field
`"localComputerId": "mac"` (or `"pc"`, etc.) must match one of the `computers[].id`
values. Use a **per-machine** copy of the topology if Mac and PC share one logical
config but each host should know its own id. Then run:

```bash
ekvm --config examples/samsung-m7-two-computers.json whoami
```

Send a single test key:

```bash
ekvm --config examples/samsung-m7-two-computers.json send-key samsung-m7 KEY_SOURCE
```

Switch to a configured computer:

```bash
ekvm --config examples/samsung-m7-two-computers.json switch mac
ekvm --config examples/samsung-m7-two-computers.json switch pc
ekvm --config examples/samsung-m7-two-computers.json switch mac --dry-run
ekvm --config examples/samsung-m7-two-computers.json toggle
ekvm --config examples/samsung-m7-two-computers.json status
```

Use **`--dry-run`** on **`switch`** or **`toggle`** to print the same plan without
sending TV keys, writing DDC/CI, opening **inputAgent** TCP connections, spawning
**input handoff** subprocesses, or updating the `.ekvm-active` file.

Each successful `switch` writes a small sidecar file next to the topology
(`<config>.ekvm-active`) with the last target computer id, **after** monitors,
any configured **inputAgent** notify, and any **input handoff** succeed. If
either notify or handoff fails, monitors stay as switched but the sidecar is
**not** updated (see Phase 3 section above). `toggle`
uses that to pick the next computer in sorted order among ids that appear on monitor inputs
(two-computer desk: flip). With no state and exactly two candidates, the first
`toggle` targets the second id in sorted order; run an explicit `switch` once if
you need to align.

With `pip install -e .` from the eKVM repo, `--config examples/...` is resolved
against that repo when the file is not under the current working directory, so
you do not have to `cd` into the repo first.

**Which config file is that on your PC?** The string you pass is turned into a
full path. For example, from `C:\Users\aardel` with an editable install from
`Dropbox\eKVM`, this:

`ekvm --config examples\samsung-m7-two-computers.json tray`

loads **`<your-eKVM-repo>\examples\samsung-m7-two-computers.json`** — the folder
where you ran `pip install -e .` (for example `Dropbox\eKVM` on your machine). You do **not** need `C:\Users\aardel\.config\ekvm\config.json` unless
you want to run `ekvm` with **no** `--config`. The TV IP, sequences, and
`tokenFile` in that example are what eKVM uses. Last-active / toggle state is
stored next to it as **`samsung-m7-two-computers.json.ekvm-active`** in the same
`examples` folder.

## macOS

Short copy-paste reference for the Mac (also in **`MACOS.md`** in this repo).

The **same** `ekvm` CLI and optional tray work on macOS as on Windows (Python 3.10+).

1. Install from a copy of the repo (iCloud/Dropbox/git clone — same as Windows):

   ```bash
   cd /path/to/eKVM
   python3 -m pip install -e ".[tray]"
   ```

2. Run commands like on Windows (use `python3` if `python` is not on your `PATH`):

   ```bash
   ekvm --config examples/samsung-m7-two-computers.json validate
   ekvm --config examples/samsung-m7-two-computers.json tray
   ```

3. **Default config path** when you omit `--config`: `~/.config/ekvm/config.json`
   (same `DEFAULT_CONFIG_PATH` as on Linux). Create it or pass `--config` to your JSON.

4. **Tray icon**: with `pystray`, the icon appears in the **menu bar** (top-right area),
   not the Windows system tray. Logs: `~/.config/ekvm/tray.log`.

5. **TV pairing**: first `send-key` / `switch` may show the on-screen pairing prompt;
   accept it on the monitor. Token path in the example is `~/.config/ekvm/samsung-m7.token`.

6. **Network**: the Mac must reach the monitor IP (e.g. `192.168.1.110:8002`). Allow
   outgoing TLS in the firewall if you use a strict profile.

On macOS, `pip install -e ".[tray]"` also installs **PyObjC** wheels
**`pyobjc-framework-Cocoa`** and **`pyobjc-framework-Quartz`** (declared in
`pyproject.toml` for `sys_platform == 'darwin'` only; Windows installs skip them).

Show how a stored sequence expands before sending keys:

```bash
ekvm --config examples/samsung-m7-two-computers.json sequence-preview samsung-m7 mac
```

Interactively record a new sequence into the same JSON file (monitor must
already list that computer under `inputs`):

```bash
ekvm --config examples/samsung-m7-two-computers.json calibrate samsung-m7 pc
```

On first connection, the Samsung M7 should show an on-screen pairing prompt.
Accept it on the monitor. The token will be saved to the configured
`tokenFile`.

## System tray (optional)

Install tray dependencies, then start the icon from the same config you use on
the command line:

```bash
pip install -e ".[tray]"
ekvm --config examples/samsung-m7-two-computers.json tray
```

Or use the `ekvm-tray` launcher (default `--config`: `~/.config/ekvm/config.json` on
macOS/Linux, `%USERPROFILE%\.config\ekvm\config.json` on Windows):

```bash
ekvm-tray --config examples/samsung-m7-two-computers.json
```

The menu runs `toggle`, `switch <id>`, and `status` in background subprocesses;
logs go to `~/.config/ekvm/tray.log` on macOS/Linux or
`%USERPROFILE%\.config\ekvm\tray.log` on Windows. On Windows you can use `pythonw`
to hide the console; on macOS, starting the tray from Terminal is typical.

## External reference notes

Curated third-party URLs and findings (macOS display tooling, Windows virtual displays, etc.) live under **`docs/references/`** — start at [`docs/references/README.md`](docs/references/README.md).

## Next Milestones

1. **Windows PC -> Mac virtual HID test:** build `drivers/macos/virtual-hid-helper`
   on the Mac, run the Mac agent with `EKVM_MACOS_INJECT_BACKEND=virtual-hid`,
   then run `ekvm director --to mac --check` and `ekvm director --to mac` on
   Windows.
2. Global hotkey inside the app (or OS shortcuts to `ekvm toggle`) and clearer tray
   feedback when a switch fails (today: inspect `tray.log`).
3. Exercise multi-monitor configs on hardware (`examples/m7-and-manual-second.json`).
4. Phase 4: shared topology / multi-host active state.
5. Add the visual setup canvas that generates the topology config.
6. Package the Mac DriverKit virtual HID path under eKVM signing once Apple
   entitlements are ready; more monitor backends as needed.
