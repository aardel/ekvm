# Reference: Virtual Display Driver (Windows)

**Purpose:** Capture the [VirtualDrivers/Virtual-Display-Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver) project URL, summary, and implications for eKVM so contributors can revisit **Windows indirect display (IDD) virtual monitors** without re-researching. This folder is **reference only**—not a dependency of eKVM.

**Last reviewed:** May 2026  
**eKVM context:** eKVM switches **physical** monitor inputs (Samsung Tizen, DDC/CI, manual). A virtual display is a **software** adapter; it does not replace Tizen or DDC workflows but can change **how many displays Windows enumerates** and how users run **headless / streaming** setups (Sunshine, Moonlight, OBS, VR).

---

## Primary URL

| Resource | URL |
|----------|-----|
| **Virtual Display Driver (HDR)** | https://github.com/VirtualDrivers/Virtual-Display-Driver |

**Distribution:** [Releases](https://github.com/VirtualDrivers/Virtual-Display-Driver/releases) (installer + Virtual Driver Control app). **WinGet:** `winget install --id=VirtualDrivers.Virtual-Display-Driver -e`

---

## What it is

- **Windows 10 / 11** driver that exposes one or more **virtual monitors** (Indirect Display Driver / **IddCx** lineage, forked from [ge9/IddSampleDriver](https://github.com/ge9/IddSampleDriver) / Microsoft’s sample).
- Behaves like a normal display in **Settings** and **Device Manager** for resolution, layout, and capture/streaming tools.
- Supports **custom resolutions and refresh rates**, optional **custom EDID**, **HDR** paths on supported Windows builds, **PCI/LUID-aware GPU selection** (multi-GPU), and community PowerShell scripts (see repo **Wiki** and **Community Scripts**).
- Companion **Virtual Driver Control (VDC)** app for install/uninstall; advanced users can edit `C:\VirtualDisplayDriver\vdd_settings.xml` (default path per upstream README).

**Typical uses (upstream):** VR, OBS, **Sunshine** / remote desktop streaming, headless boxes that still need a “monitor” for GPU full acceleration.

**Dependencies:** Microsoft **Visual C++ Redistributable** (upstream documents `vcruntime140.dll` errors if missing).

---

## Operational risks (documented upstream)

- **Major GPU or chipset driver updates:** upstream recommends **uninstalling VDD first**; otherwise Windows may re-enumerate displays and **prioritize the virtual adapter**, causing a **black screen** on boot (physical panel shows nothing while the session is alive).
- **Recovery:** Safe Mode → Device Manager → uninstall virtual display; or `Win + P` and arrow keys to cycle projection modes from a black screen.
- **ARM64:** may require test signing on some Windows 11 24H2 scenarios (see upstream comparison table).

These are **desk-stability** concerns for anyone running eKVM on the same Windows install as VDD—not bugs in eKVM.

---

## Findings relevant to eKVM (later)

1. **Display enumeration** — Virtual adapters appear alongside physical panels. Any workflow that picks monitors by **index** (`monitorIndex` in topology) can shift if VDD is added, removed, or updated. Prefer stable identification where the stack allows (upstream has improved naming/LUID/PCI metadata; eKVM’s `monitorcontrol` path uses vendor index—worth re-validating when VDD is present).

2. **DDC/CI** — Virtual IDD monitors generally **do not** expose the same DDC/CI input-select VCPs as a physical desktop monitor. Keep **`ddc-ci`** entries pointed at **real** displays; model virtual screens as **out of scope** for input switching or use **`manual`** if the topology must mention them for human clarity only.

3. **Headless / streaming desks** — Users who run **Sunshine + Moonlight** or similar often rely on VDD so the host has a render target. eKVM does not need to drive VDD, but **support docs** might someday note “if your only ‘monitor’ on the PC is virtual, Samsung/DDC switching still applies to physical panels elsewhere on the desk.”

4. **No merge target** — Kernel-mode signed driver + separate control app; eKVM stays user-mode. Relationship is **documentation and desk topology awareness**, not code integration.

---

## Related projects (upstream comparison)

The repository README compares other IDD implementations (IddCx versions, HDR, signed builds, etc.), including names such as **usbmmid_v2**, **virtual-display-rs**, **parsec-vdd**, and **RustDesk Idd driver**. Use their table as a starting point if you evaluate alternatives; links live in the [upstream README](https://github.com/VirtualDrivers/Virtual-Display-Driver/blob/master/README.md).

---

## Other eKVM reference folders

- macOS display tooling (DDC ergonomics, MonitorControl, ddcctl, etc.): [monitor-control-macOS](../monitor-control-macOS/README.md)

---

## Changelog

| Date | Change |
|------|--------|
| 2026-05 | Initial capture from [VirtualDrivers/Virtual-Display-Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver). |
