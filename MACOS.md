# eKVM on macOS

Quick reference for running eKVM from this repo on a Mac. The CLI and optional tray are the same Python package as on Windows; there is no separate Mac-only installer.

## Prerequisites

- **Python 3.10+** (`python3 --version`). Use [python.org](https://www.python.org/downloads/macos/) or Homebrew (`brew install python`) if needed.
- A copy of this **eKVM** folder (Dropbox, git clone, etc.).
- The Mac on the **same LAN** as the Samsung TV/monitor (for `192.168.x.x` in your config).

## Install (once per machine / venv)

In Terminal:

```bash
cd /path/to/eKVM
python3 -m pip install --upgrade pip
python3 -m pip install -e ".[tray]"
```

The `[tray]` extra installs `pystray`, `Pillow`, and on macOS only **PyObjC** wheels
used by the menu-bar icon: **`pyobjc-framework-Cocoa`** and **`pyobjc-framework-Quartz`**
(Python 3.10+ / PyObjC 12+). Older docs mentioned `pyobjc-framework-AppKit` alone; on
current PyPI, AppKit is supplied via **Cocoa**, so the project pins Cocoa + Quartz
with `sys_platform == 'darwin'` in `pyproject.toml`.

## Everyday commands

From any directory, as long as you installed with `pip install -e .` from this repo, a relative config path like `examples/...` is resolved against **this repo** if the file is not in your current folder:

```bash
ekvm --config examples/samsung-m7-two-computers.json validate
ekvm --config examples/samsung-m7-two-computers.json doctor
ekvm --config examples/samsung-m7-two-computers.json whoami
ekvm --config examples/samsung-m7-two-computers.json status
ekvm --config examples/samsung-m7-two-computers.json switch mac
ekvm --config examples/samsung-m7-two-computers.json switch pc
ekvm --config examples/samsung-m7-two-computers.json switch mac --dry-run
ekvm --config examples/samsung-m7-two-computers.json toggle
```

**Tray (menu bar icon):**

```bash
ekvm --config examples/samsung-m7-two-computers.json tray
```

Or:

```bash
ekvm-tray --config examples/samsung-m7-two-computers.json
```

The icon appears in the **menu bar** (top of the screen), not the Windows-style tray.

## Paths on macOS

| What | Path |
|------|------|
| Default topology (if you omit `--config`) | `~/.config/ekvm/config.json` |
| Tray log | `~/.config/ekvm/tray.log` |
| Example token in JSON | `~/.config/ekvm/samsung-m7.token` (create parent dirs on first run if needed) |
| Last active computer (sidecar) | Next to your topology file: `<config>.ekvm-active` |

To use the default config path:

```bash
mkdir -p ~/.config/ekvm
cp examples/samsung-m7-two-computers.json ~/.config/ekvm/config.json
# edit ~/.config/ekvm/config.json if your TV IP or token path differs
ekvm validate
ekvm tray
```

## First connection to the Samsung TV

1. Run `send-key` or `switch` once.
2. Accept the **on-screen pairing** prompt on the monitor.
3. The token file path comes from `backendConfig.tokenFile` in your JSON (example uses `~/.config/ekvm/samsung-m7.token`).

## Firewall / network

- The Mac must reach the TV **IP and port** in your config (often port **8002**, TLS).
- If nothing connects, confirm Wi‑Fi/Ethernet, same subnet, and that the TV’s remote access / local API is allowed in the TV’s settings.

## If `ekvm` is not found

Either activate the **venv** where you installed eKVM, or run:

```bash
python3 -m ekvm.cli --config examples/samsung-m7-two-computers.json validate
```

## More detail

- Full project readme: `README.md` (includes a **macOS** section and Windows differences).
- Desk / M7 behaviour: `HANDOFF.md`, `M7_FINDINGS.md`, `ROADMAP.md`.
