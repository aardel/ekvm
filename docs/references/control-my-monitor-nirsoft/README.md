# Reference: ControlMyMonitor (NirSoft, Windows)

**Purpose:** Capture [ControlMyMonitor](https://www.nirsoft.net/utils/control_my_monitor.html) for contributors who want a **Windows DDC/CI explorer and command-line** companion to eKVM’s built-in **`ddc-ci`** backend (Python [`monitorcontrol`](https://pypi.org/project/monitorcontrol/)). Reference only—not shipped with eKVM.

**Last reviewed:** May 2026

---

## Primary URL

| Resource | URL |
|----------|-----|
| **ControlMyMonitor** (product page, docs, download link) | https://www.nirsoft.net/utils/control_my_monitor.html |
| **Direct download** (zip, no installer) | https://www.nirsoft.net/utils/controlmymonitor.zip |

**Author:** Nir Sofer (NirSoft). **Requirements:** Windows Vista through Windows 11; hardware/OS path must support **DDC/CI**.

---

## What it does

- **GUI:** Lists monitor **VCP** (Virtual Control Panel) features—brightness, contrast, input port, etc.—and lets you read/write values.
- **Command line:** Same operations without the UI, e.g. **`/SetValue`**, **`/GetValue`**, **`/SetValueIfNeeded`**, **`/ChangeValue`**, power helpers **`/TurnOff`**, **`/TurnOn`**, **`/SwitchOffOn`**, config **`/SaveConfig`** / **`/LoadConfig`**, export formats (`/stab`, `/sjson`, …).
- **Monitor selection:** Use strings such as **`Primary`**, **`Secondary`**, **`\\.\DISPLAYn\Monitor0`**, serial number, **Short Monitor ID** (from *Copy Monitor Strings* / Ctrl+M), etc.—useful when multiple panels need disambiguation beyond a numeric index.

**Input source (relevant to eKVM):** VCP code **0x60** (decimal **60**) — *Input Select*. Example from NirSoft docs:

`ControlMyMonitor.exe /SetValue "\\.\DISPLAY3\Monitor0" 60 3`

(Actual numeric source values depend on the monitor’s MCCS implementation; discover via the GUI or `/stab`.)

---

## Findings useful for eKVM desks

1. **Debugging** — When `monitorcontrol` / `ekvm doctor` disagrees with the panel, ControlMyMonitor shows **raw VCP codes**, **current values**, and **possible values** when the firmware exposes them. Faster than guessing `inputSource` enum strings alone.

2. **Input Select quirks** — NirSoft documents **“Input Select - Use Only One Byte”** (Options menu; historically `UseOnlyOneByte` in `ControlMyMonitor.cfg`) for monitors that return wrong multi-byte values. Same class of problem eKVM users hit with picky EDID/MCCS implementations.

3. **AMD driver note (Jan 2026, per NirSoft page)** — Some Adrenalin builds report **“Error 87: The parameter is incorrect”** for DDC/CI; upstream suggests rolling back the GPU driver until AMD fixes it. Treat as **environment** failure, not an eKVM bug.

4. **DDC errors** — Codes like **0xC0262582**, **0xC0262583** mean the OS cannot complete DDC/CI on that link. NirSoft suggests cable/port changes, GPU driver updates, and—important for KVM users—**trying without a KVM switch** in the path when diagnosing.

5. **KVM hardware** — Page explicitly mentions **KVM switches** as a common failure point for DDC—aligned with eKVM’s “software KVM” positioning: you still depend on the **electrical path** supporting MCCS.

---

## Does it make sense for the eKVM *product*?

| Approach | Verdict |
|----------|---------|
| **Ship or bundle `ControlMyMonitor.exe` inside eKVM** | **No.** NirSoft’s license is **freeware** with redistribution rules (e.g. must not be sold or distributed as part of a commercial product without meeting their terms). A commercial eKVM build should not embed the binary; users may download it themselves from NirSoft. |
| **Document as optional power-user / debug tool** | **Yes.** Same problem domain as `ddc-ci`, complementary GUI + CLI. |
| **Call it from `inputHandoff`** | **Optional per-desk hack.** User installs NirSoft’s zip somewhere and invokes `ControlMyMonitor.exe /SetValue …` after or instead of Python DDC—eKVM does not need first-class code for this unless you later add a generic “external command” DDC backend. |
| **Replace `monitorcontrol` in core** | **Not by default.** Python integration is already the supported path; NirSoft is a separate executable and monitor identification model (`DISPLAYn\Monitor0` vs library enumeration). |

---

## Related NirSoft articles (on-site)

Linked from the main page for deeper CLI recipes:

- [Set monitor input source from command line](https://www.nirsoft.net/articles/set_monitor_input_source_command_line.html)
- [Turn off / on a single monitor from command line](https://www.nirsoft.net/articles/turn_off_single_monitor_command_line.html)
- [Brightness / contrast / get current brightness](https://www.nirsoft.net/articles/change_monitor_brightness_command_line.html) (and related articles on the same site)

---

## Other eKVM reference folders

- [Index of all reference notes](../README.md)

---

## Changelog

| Date | Change |
|------|--------|
| 2026-05 | Initial capture from NirSoft ControlMyMonitor page; fit analysis for eKVM. |
