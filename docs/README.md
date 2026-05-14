# eKVM Docs

The current product direction is:

```text
Windows PC physical keyboard/mouse
-> eKVM director + wire protocol
-> macOS ekvm-input-agent
-> DriverKit virtual HID helper
-> Mac sees virtual keyboard/mouse
```

No Linux bridge device or hardware KVM is required for the normal Mac/PC path.
VirtualHere remains proof that the user experience is right, not a planned
shipping dependency.

## Main docs

- `../README.md` - install, CLI, current capabilities.
- `../ROADMAP.md` - phased product plan and current Phase 3 status.
- `../HANDOFF.md` - concise state for a future development session.
- `macos-virtual-hid-driverkit-research.md` - chosen macOS virtual HID path.
- `../drivers/macos/README.md` - Mac helper scaffold and test commands.

## Reference docs

`references/` contains third-party research notes for monitor/display tooling.
Those notes are not runtime dependencies and do not define the product path.
