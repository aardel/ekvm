# Reference: GitHub — desk switching, DDC/CI, software KVM

**Purpose:** Curated **open-source repositories** that overlap eKVM’s problem space (monitor input automation, DDC/CI, multi-PC desks, Tizen LAN control). Use for **architecture ideas**, optional tooling, or future backends—not as bundled dependencies unless you explicitly choose otherwise.

**Last reviewed:** May 2026  
**eKVM context:** Topology-driven **`samsung-tizen`**, **`ddc-ci`** (Python [`monitorcontrol`](https://pypi.org/project/monitorcontrol/)), **`manual`**, and Phase 3 input agents—see root `README.md` and `ROADMAP.md`.

---

## Already in eKVM’s stack (peer repos)

| Project | URL | Role |
|---------|-----|------|
| **monitorcontrol** | https://github.com/newAM/monitorcontrol | Python DDC/CI; eKVM `ddc-ci` backend on Windows/Linux. |
| **samsung-tv-ws-api** (`samsungtvws` on PyPI) | https://github.com/xchwarze/samsung-tv-ws-api | Tizen WebSocket client family used with Samsung smart monitors/TVs. |

---

## Strong fit — monitor + desk automation (read the code / issues)

| Project | URL | Why it matters for eKVM |
|---------|-----|---------------------------|
| **display-switch** | https://github.com/haimgel/display-switch | Rust: reacts to **USB switch** attach/detach and drives **DDC/CI input** per monitor; macOS, Windows, Linux. Rich real-world edge cases—good reference for configs and failure modes. |
| **display-switch-keycombo** | https://github.com/alexVinarskis/display-switch-keycombo | Rust fork: **keyboard combo** triggers instead of USB detection—closer to “global hotkey → switch all DDC monitors” without extra hardware. |
| **SimpleKVM** | https://github.com/fiddyschmitt/SimpleKVM | C#, **Windows**: USB switch + **DDC**, multi-monitor. Useful for Windows-only UX patterns (even if eKVM stays cross-platform Python/Rust). |

---

## Native DDC on Linux / Rust building blocks

| Project | URL | Why it matters for eKVM |
|---------|-----|---------------------------|
| **ddcutil** | https://github.com/rockowitz/ddcutil | C: **Linux** CLI + **libddcutil**; input source, brightness, diagnostics. Alternative or complement to `monitorcontrol` if you add a first-class Linux subprocess/native path. |
| **ddc-hi-rs** | https://github.com/arcnmx/ddc-hi-rs | Rust high-level DDC/CI; backends via i2c / WinAPI / optional NVAPI paths. |
| **ddcset-rs** | https://github.com/arcnmx/ddcset-rs | Rust CLI using `ddc-hi`; `cargo install ddcset`. Optional **user-installed** tool alongside `ekvm` for scripting or experiments. |
| **ddc-rs** (traits / low level) | https://github.com/arcnmx/ddc-rs | Lower-level Rust traits; relevant if monitor logic moves next to **`ekvm-input-agent`** in Rust. |

---

## Smaller tools and scripts

| Project | URL | Why it matters for eKVM |
|---------|-----|---------------------------|
| **display-input-switcher** | https://github.com/3urobeat/display-input-switcher | Shell-oriented **input switching** recipes (Linux/Windows ideas); reference, not a core dependency. |
| **pyddcci** | https://github.com/ruipin/pyddcci | Python DDC/CI CLI/library with YAML config. Overlaps **`monitorcontrol`**—evaluate only if a specific capability gap appears. |
| **screen-switch** | https://github.com/twstokes/screen-switch | HTTP service + **m1ddc**-style switching (macOS-oriented). Reference if you document a **macOS helper EXE** invoked from `inputHandoff` or a future native DDC path. |

---

## Tizen / Samsung (alternative client)

| Project | URL | Why it matters for eKVM |
|---------|-----|---------------------------|
| **tizenws** | https://github.com/caphm/tizenws | Lightweight **async** Tizen WebSocket client. Possible experimental alternative to `samsungtvws`; would require deliberate API review and parity testing against your M7 sequences. |

---

## Same problem words, different scope (caution)

| Project | URL | Note |
|---------|-----|------|
| **Input Leap** | https://github.com/input-leap/input-leap | **Keyboard/mouse** sharing (Barrier lineage). eKVM’s end state is **first-party input** (`ROADMAP.md`); use as **UX/protocol reference** or interim handoff, not a merge target. |
| **thatoddmailbox/kvm** | https://github.com/thatoddmailbox/kvm | **Open hardware** HDMI KVM firmware/PCB—not application-level integration with eKVM. |

---

## Discovery on GitHub

| Resource | URL |
|----------|-----|
| Topic **ddc-ci** | https://github.com/topics/ddc-ci |

Many small experiments live under this topic; treat it as a **funnel**, not a quality gate.

---

## Related notes in this repo

- [macOS display apps and tooling](../monitor-control-macOS/README.md) (MonitorControl, ddcctl, BetterDisplay, …)
- [Windows virtual display driver (IDD)](../virtual-display-driver-windows/README.md)
- [NirSoft ControlMyMonitor (Windows DDC GUI/CLI)](../control-my-monitor-nirsoft/README.md)
- [Index of all reference notes](../README.md)

---

## Changelog

| Date | Change |
|------|--------|
| 2026-05 | Initial list from GitHub search: desk switching + DDC + Tizen peers. |
