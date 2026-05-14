# Third-party source snapshots

This directory holds source snapshots used for protocol and driver research.
Do not treat these directories as normal eKVM product code until the license,
security model, signing requirements, and maintenance plan are written down in
`docs/`.

## karabiner-driverkit-virtualhiddevice

- Upstream: https://github.com/pqrs-org/Karabiner-DriverKit-VirtualHIDDevice
- Snapshot: shallow clone taken for eKVM virtual HID research. Prebuilt packages
  under upstream `dist/` are intentionally omitted from this repo.
- License: public domain / Unlicense (`LICENSE.md` in the snapshot).
- Fit: macOS virtual keyboard and mouse using DriverKit, with a C++ client
  library that user-space software can call.
- Caveat: shipping an eKVM-branded DriverKit system extension requires Apple
  DriverKit entitlements, signing, notarization, and explicit user approval on
  macOS.
