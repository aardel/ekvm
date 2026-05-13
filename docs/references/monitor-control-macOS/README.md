# Reference: macOS display control ecosystem (MonitorControl & related)

**Purpose:** Capture URLs, explanations, and findings so eKVM contributors can revisit **macOS DDC/CI ergonomics, compatibility caveats, and related tooling** without re-researching. This folder is **reference only**—not a dependency or submodule of eKVM.

**Last reviewed:** May 2026  
**eKVM context:** See repository root `README.md`, `ROADMAP.md`, and `M7_FINDINGS.md`. eKVM uses Python [`monitorcontrol`](https://pypi.org/project/monitorcontrol/) for DDC on Windows/Linux; **macOS DDC via that stack is not supported** today—use `manual`, external tools (e.g. `ddcctl`), or a future native backend.

**Other reference folders:** [Windows virtual display driver (IDD)](../virtual-display-driver-windows/README.md) · [Index of all reference notes](../README.md)

---

## Primary URL (analyzed project)

| Resource | URL | Notes |
|----------|-----|--------|
| **MonitorControl** (macOS app, Swift) | https://github.com/MonitorControl/MonitorControl | Menubar app: brightness, volume, contrast; native OSD; DDC + Apple-native + gamma + shade fallbacks. |

**Install (downstream users, not eKVM):** Homebrew `brew install --cask monitorcontrol` — see project README on GitHub.

---

## Related URLs (same problem space on macOS)

| Resource | URL | Notes |
|----------|-----|--------|
| **ddcctl** (CLI, macOS DDC) | https://github.com/kfix/ddcctl | Command-line DDC; MonitorControl credits this lineage. Useful when scripting input/brightness from the shell until eKVM has a native macOS DDC path. |
| **BetterDisplay** | https://github.com/waydabber/BetterDisplay | Advanced display management; DDC on paths where Apple’s stack is limited (e.g. some HDMI scenarios). Maintainer overlap with MonitorControl ecosystem. |
| **Lunar** | https://lunar.fyi/ (app site; repo may move) | Commercial/open-core brightness automation; cited in MonitorControl credits for M1 DDC-related work. |
| **Python `monitorcontrol` (PyPI)** | https://pypi.org/project/monitorcontrol/ | Library eKVM already uses for `ddc-ci` on **Windows/Linux**—not a fork of the GitHub MonitorControl app. |
| **m1ddc** (often used on Apple Silicon) | https://github.com/MonitorControl/m1ddc | Separate small utility for DDC from Macs; appears in eKVM docs (`M7_FINDINGS.md`) as a probe tool. |

---

## Findings: what is strong in MonitorControl (ideas for eKVM later)

1. **Layered backends** — Order of attempt: hardware DDC where possible; Apple-native APIs for built-in / Apple displays; **gamma** and **shade** when the panel or link cannot do hardware control (virtual displays, DisplayLink, some TVs). eKVM can mirror the *pattern* (capability flags + fallback) without adopting brightness features.

2. **Compatibility documentation** — Clear warnings (e.g. **built-in HDMI on many M1/M2/M3 Macs** often unsuitable for DDC; prefer USB-C; DisplayLink limitations). Aligns with desk documentation eKVM users need when wiring `ddc-ci` vs `manual` vs Samsung Tizen.

3. **Multi-display UX concepts** — Per-display targeting, sync shortcuts, “advanced settings.” Maps to eKVM’s JSON topology (`monitors[]`, `monitorIndex`, backends).

4. **macOS integration** — Menubar presence, optional **Accessibility** for media/brightness keys, Sparkle updates. Relevant if eKVM adds global hotkeys or a richer macOS shell beyond the current tray.

5. **Not a substitute for Samsung M7 input switching** — Smart monitors like M-series often **do not respond to DDC/CI** on the paths people use (see `M7_FINDINGS.md`). MonitorControl’s strengths are **standard desktop panels** over cooperative links—not Tizen WebSocket workflows.

---

## Integration stance (aligned with `ROADMAP.md`)

- Treat these projects as **reference material** (protocols, I2C/DDC pitfalls, UX patterns), not as something to vendor inside eKVM’s core Python/Rust stack without a deliberate decision.
- A plausible **future** direction: a **macOS-specific DDC backend** (small native helper or Rust in `ekvm-input-agent`) informed by the same constraints documented in MonitorControl / BetterDisplay / `ddcctl`, callable from `ekvm switch`.

---

## Changelog

| Date | Change |
|------|--------|
| 2026-05 | Initial capture after analysis of MonitorControl + mapping to eKVM. |
