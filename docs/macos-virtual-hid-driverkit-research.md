# macOS Virtual HID DriverKit Research

## Decision

For the software-only KVM product path, the Mac should receive keyboard and
mouse as virtual HID devices, not as ordinary Accessibility-only event
injection. The best open-source starting point found so far is
`pqrs-org/Karabiner-DriverKit-VirtualHIDDevice`, vendored as a source snapshot
under `third_party/karabiner-driverkit-virtualhiddevice`.

This keeps us on the VirtualHere-style idea the desk test proved: the target
Mac sees a real input device. It does not require a Linux USB gadget bridge or
any extra hardware.

## Why this candidate

- It implements both a virtual keyboard and virtual mouse using macOS DriverKit.
- macOS recognizes those devices like physical hardware.
- It provides a header-only C++ client library for user-space control.
- The main project is public domain / Unlicense, which is favorable for a
  commercial eKVM product after dependency review.
- It is actively aligned with modern macOS DriverKit instead of old kernel
  extension patterns.

## Constraints

This is not a simple Python/Rust dependency.

- Building and distributing the driver requires Apple DriverKit entitlements.
- The user must approve the system extension in macOS Privacy & Security.
- The controlling process must run with enough privilege to talk to the virtual
  device daemon.
- Signing, notarization, uninstall, upgrades, and failure recovery become
  first-class product work.

These constraints are acceptable for the long-term product because they buy us
the right behavior: low-latency keyboard/mouse delivery through a virtual HID
device rather than fragile desktop-event injection.

## Architecture

```mermaid
flowchart LR
    PC["Windows PC\nphysical keyboard + mouse"]
    Capture["eKVM capture/director\nRaw Input + hooks"]
    Wire["eKVM input protocol\nLAN, authenticated"]
    MacDaemon["eKVM Mac HID daemon\nroot/helper process"]
    Driver["DriverKit virtual HID\nkeyboard + mouse"]
    MacOS["macOS apps\nsee real HID input"]

    PC --> Capture --> Wire --> MacDaemon --> Driver --> MacOS
```

The current `ekvm-input-agent` remains useful as the transport and fallback
injector. The Mac receiver should gain a DriverKit-backed injection backend:

1. Keep the existing wire protocol for pairing, routing, and testing.
2. Add a macOS virtual HID backend beside the current CoreGraphics backend.
3. Build a small native helper that links the Karabiner virtual HID client
   interface or an eKVM-owned fork of it.
4. Later fold the helper into the GUI/agent installer once signing is solved.

The first backend hook now exists in `ekvm-input-agent`:

```bash
# Default today: CoreGraphics fallback
./target/release/ekvm-input-agent probe

# Future DriverKit route; requires the helper binary on the Mac
export EKVM_MACOS_VIRTUAL_HID_HELPER="$PWD/drivers/macos/virtual-hid-helper/build/Release/ekvm-virtual-hid-helper"
EKVM_MACOS_INJECT_BACKEND=virtual-hid ./target/release/ekvm-input-agent probe
```

`probe` prints both `inject_backend` and `inject_backends_available`, so the GUI
can later warn when the Mac is still using the fallback instead of the virtual
HID path. When the virtual HID backend receives events, it starts
`ekvm-virtual-hid-helper stdio` and keeps that process alive so key/button state
is preserved between down/up messages.

## USB/IP and broader devices

USB/IP is still interesting for non-HID devices, but it is not the shortest
path for keyboard and mouse on macOS. The weak point is the Mac client side:
Linux has in-kernel USB/IP pieces, Windows has projects such as `usbipd-win`,
but a maintained macOS virtual host controller/client stack is not readily
available as a drop-in open-source dependency.

So the product split should be:

- Keyboard/mouse: eKVM protocol plus macOS virtual HID DriverKit backend.
- Other USB peripherals: later USB/IP or VirtualHere-alternative research.
- VirtualHere: reference/proof only, not the planned shipping dependency.
- Linux USB gadget bridge: optional lab path only, not required for the product.

## Next implementation slice

1. Add an `ekvm-input-agent` backend trait so macOS can choose
   `coregraphics` or `virtual-hid`.
2. Build a Mac-only proof helper that accepts simple keyboard and relative mouse
   commands and forwards them into Karabiner's virtual HID service client.
3. Add a GUI setting: `Mac input mode = Accessibility fallback | Virtual HID`.
4. Keep Windows as the first capture/server side because that is the user desk
   we are validating: physical keyboard/mouse attached to PC, Mac as receiver.

## Sources

- Karabiner DriverKit virtual HID project:
  https://github.com/pqrs-org/Karabiner-DriverKit-VirtualHIDDevice
- Apple DriverKit entitlement guidance:
  https://developer.apple.com/documentation/driverkit/requesting-entitlements-for-driverkit-development
- Apple system extensions overview:
  https://developer.apple.com/system-extensions/
- Apple installing system extensions and drivers:
  https://developer.apple.com/documentation/systemextensions/installing-system-extensions-and-drivers
