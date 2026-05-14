# eKVM macOS Virtual HID Driver

This directory is the planned home for the eKVM-owned macOS virtual HID work.
The first implementation should be a thin proof around the vendored
Karabiner DriverKit virtual HID source in
`third_party/karabiner-driverkit-virtualhiddevice`.

## Goal

Make the Mac see eKVM keyboard and mouse input as real virtual HID devices, so
the final product does not depend on VirtualHere, Synergy, Barrier, Deskflow, or
a hardware bridge.

## Planned pieces

- DriverKit system extension package.
- Privileged daemon/helper that owns the virtual HID connection.
- Agent backend used by `ekvm-input-agent` on macOS.
- Installer/uninstaller and permission diagnostics.
- GUI controls for setup, status, and fallback mode.

## Current hook

`ekvm-input-agent` now recognizes `EKVM_MACOS_INJECT_BACKEND` on macOS:

- unset, `coregraphics`, or `cg`: use the existing CoreGraphics fallback.
- `virtual-hid`, `virtualhid`, or `driverkit`: select the DriverKit helper
  backend.

Set `EKVM_MACOS_VIRTUAL_HID_HELPER` to the built helper binary. If unset, the
agent looks for `ekvm-virtual-hid-helper` on `PATH`.

## Helper prototype

`virtual-hid-helper/` is a Mac-only C++ command-line helper scaffold. It wraps
Karabiner's `virtual_hid_device_service::client` and exposes a tiny stdio
protocol that the Rust agent can later drive:

```text
PING
KEY 0x41 down
KEY 0x41 up
REL 20 -5
BTN 0 down
BTN 0 up
QUIT
```

Build on macOS with Xcode and XcodeGen:

```bash
cd drivers/macos/virtual-hid-helper
make
sudo ./build/Release/ekvm-virtual-hid-helper probe
sudo ./build/Release/ekvm-virtual-hid-helper stdio
```

This assumes the Karabiner DriverKit package/daemon is installed and activated.
The final product should replace that assumption with an eKVM-signed DriverKit
package once Apple entitlements are ready.

To test through the Rust agent on the Mac:

```bash
export EKVM_MACOS_INJECT_BACKEND=virtual-hid
export EKVM_MACOS_VIRTUAL_HID_HELPER="$PWD/drivers/macos/virtual-hid-helper/build/Release/ekvm-virtual-hid-helper"
./target/release/ekvm-input-agent serve --bind 0.0.0.0:19735 --token SECRET
```

## Non-goals

- Requiring a Linux bridge device.
- Shipping VirtualHere as the product dependency.
- Treating old IOKit/kext projects as the main path.
