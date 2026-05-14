//! Input event inject - Windows SendInput, macOS CoreGraphics, Linux uinput.
//!
//! All functions accept Windows virtual-key codes on the wire (as defined in
//! the protocol).  macOS and Linux backends translate to their native key codes
//! via static mapping tables.
//!
//! **macOS:** the default CoreGraphics backend requires the serving process to
//! be trusted for Accessibility input monitoring (System Settings > Privacy &
//! Security > Accessibility). `CGEventPost` silently drops events when the
//! permission is absent, and no error is returned.
//!
//! Set `EKVM_MACOS_INJECT_BACKEND=virtual-hid` to select the planned DriverKit
//! virtual HID backend once the eKVM macOS helper is implemented. Today that
//! backend returns a clear "not implemented" error instead of silently falling
//! back.
//!
//! **Linux:** `/dev/uinput` must be writable.  Add the user to the `input` or
//! `uinput` group, or run as root.  The virtual device is created once on first
//! inject call and reused for the lifetime of the process.

pub fn key_virtual_key(vk: u16, key_up: bool) -> Result<(), String> {
    #[cfg(windows)]
    return win::key_vk(vk, key_up);
    #[cfg(target_os = "macos")]
    return mac::key_vk(vk, key_up);
    #[cfg(target_os = "linux")]
    return linux::key_vk(vk, key_up);
    #[cfg(not(any(windows, target_os = "macos", target_os = "linux")))]
    {
        let _ = (vk, key_up);
        Err(format!(
            "keyboard inject not implemented on {}",
            std::env::consts::OS
        ))
    }
}

/// Press then release a single virtual key (legacy `MSG_TEST_VK` behavior).
pub fn tap_virtual_key(vk: u16) -> Result<(), String> {
    key_virtual_key(vk, false)?;
    key_virtual_key(vk, true)?;
    Ok(())
}

pub fn mouse_move_rel(dx: i16, dy: i16) -> Result<(), String> {
    #[cfg(windows)]
    return win::mouse_move_rel(dx, dy);
    #[cfg(target_os = "macos")]
    return mac::mouse_move_rel(dx, dy);
    #[cfg(target_os = "linux")]
    return linux::mouse_move_rel(dx, dy);
    #[cfg(not(any(windows, target_os = "macos", target_os = "linux")))]
    {
        let _ = (dx, dy);
        Err(format!(
            "mouse inject not implemented on {}",
            std::env::consts::OS
        ))
    }
}

/// `button`: 0 = left, 1 = right, 2 = middle.  `up` = release when true.
pub fn mouse_button(button: u8, up: bool) -> Result<(), String> {
    #[cfg(windows)]
    return win::mouse_button(button, up);
    #[cfg(target_os = "macos")]
    return mac::mouse_button(button, up);
    #[cfg(target_os = "linux")]
    return linux::mouse_button(button, up);
    #[cfg(not(any(windows, target_os = "macos", target_os = "linux")))]
    {
        let _ = (button, up);
        Err(format!(
            "mouse inject not implemented on {}",
            std::env::consts::OS
        ))
    }
}

/// Short label printed by `probe` to identify the selected inject backend.
pub fn inject_backend() -> &'static str {
    #[cfg(windows)]
    return "windows_sendinput";
    #[cfg(target_os = "macos")]
    return mac::backend_name();
    #[cfg(target_os = "linux")]
    return "linux_uinput";
    #[cfg(not(any(windows, target_os = "macos", target_os = "linux")))]
    return "unsupported";
}

/// Short label printed by `probe` to show selectable inject backends.
pub fn available_inject_backends() -> &'static str {
    #[cfg(windows)]
    return "windows_sendinput";
    #[cfg(target_os = "macos")]
    return "macos_coregraphics,macos_virtual_hid";
    #[cfg(target_os = "linux")]
    return "linux_uinput";
    #[cfg(not(any(windows, target_os = "macos", target_os = "linux")))]
    return "unsupported";
}

// Windows

#[cfg(windows)]
mod win {
    use std::mem::{size_of, zeroed};
    use windows::Win32::UI::Input::KeyboardAndMouse::{
        SendInput, INPUT, INPUT_KEYBOARD, INPUT_MOUSE, KEYBDINPUT, KEYEVENTF_KEYUP,
        MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP,
        MOUSEEVENTF_MOVE, MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP, MOUSEINPUT, VIRTUAL_KEY,
    };

    pub fn key_vk(vk: u16, key_up: bool) -> Result<(), String> {
        if vk == 0 {
            return Err("virtual key 0 is invalid".into());
        }
        let mut inp: INPUT = unsafe { zeroed() };
        inp.r#type = INPUT_KEYBOARD;
        inp.Anonymous.ki = KEYBDINPUT {
            wVk: VIRTUAL_KEY(vk),
            wScan: 0,
            dwFlags: if key_up {
                KEYEVENTF_KEYUP
            } else {
                Default::default()
            },
            time: 0,
            dwExtraInfo: 0,
        };
        unsafe {
            let n = SendInput(&[inp], size_of::<INPUT>() as i32);
            if n != 1 {
                return Err(format!("SendInput returned {n} (expected 1)"));
            }
        }
        Ok(())
    }

    pub fn mouse_move_rel(dx: i16, dy: i16) -> Result<(), String> {
        let mut inp: INPUT = unsafe { zeroed() };
        inp.r#type = INPUT_MOUSE;
        inp.Anonymous.mi = MOUSEINPUT {
            dx: i32::from(dx),
            dy: i32::from(dy),
            mouseData: 0,
            dwFlags: MOUSEEVENTF_MOVE,
            time: 0,
            dwExtraInfo: 0,
        };
        unsafe {
            let n = SendInput(&[inp], size_of::<INPUT>() as i32);
            if n != 1 {
                return Err(format!("SendInput (mouse move) returned {n} (expected 1)"));
            }
        }
        Ok(())
    }

    pub fn mouse_button(button: u8, up: bool) -> Result<(), String> {
        let flags = match (button, up) {
            (0, false) => MOUSEEVENTF_LEFTDOWN,
            (0, true) => MOUSEEVENTF_LEFTUP,
            (1, false) => MOUSEEVENTF_RIGHTDOWN,
            (1, true) => MOUSEEVENTF_RIGHTUP,
            (2, false) => MOUSEEVENTF_MIDDLEDOWN,
            (2, true) => MOUSEEVENTF_MIDDLEUP,
            _ => return Err(format!("invalid mouse button id {button} (want 0-2)")),
        };
        let mut inp: INPUT = unsafe { zeroed() };
        inp.r#type = INPUT_MOUSE;
        inp.Anonymous.mi = MOUSEINPUT {
            dx: 0,
            dy: 0,
            mouseData: 0,
            dwFlags: flags,
            time: 0,
            dwExtraInfo: 0,
        };
        unsafe {
            let n = SendInput(&[inp], size_of::<INPUT>() as i32);
            if n != 1 {
                return Err(format!(
                    "SendInput (mouse button) returned {n} (expected 1)"
                ));
            }
        }
        Ok(())
    }
}

// macOS

#[cfg(target_os = "macos")]
mod mac {
    use core_graphics::event::{
        CGEvent, CGEventTapLocation, CGEventType, CGMouseButton, EventField,
    };
    use core_graphics::event_source::{CGEventSource, CGEventSourceStateID};
    use core_graphics::geometry::CGPoint;

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    enum Backend {
        CoreGraphics,
        VirtualHid,
    }

    fn selected_backend() -> Result<Backend, String> {
        let raw = std::env::var("EKVM_MACOS_INJECT_BACKEND").unwrap_or_default();
        let value = raw.trim().to_ascii_lowercase();
        if value.is_empty() || value == "coregraphics" || value == "cg" {
            return Ok(Backend::CoreGraphics);
        }
        if value == "virtual-hid" || value == "virtualhid" || value == "driverkit" {
            return Ok(Backend::VirtualHid);
        }
        Err(format!(
            "unknown EKVM_MACOS_INJECT_BACKEND={raw:?} (use coregraphics or virtual-hid)"
        ))
    }

    pub fn backend_name() -> &'static str {
        match selected_backend() {
            Ok(Backend::CoreGraphics) => "macos_coregraphics",
            Ok(Backend::VirtualHid) => "macos_virtual_hid",
            Err(_) => "macos_invalid_backend",
        }
    }

    /// Windows VK -> macOS CGKeyCode (kVK_* values from HIToolbox/Events.h).
    fn vk_to_cg(vk: u16) -> Option<u16> {
        Some(match vk {
            // Letters
            0x41 => 0x00, // A
            0x53 => 0x01, // S
            0x44 => 0x02, // D
            0x46 => 0x03, // F
            0x48 => 0x04, // H
            0x47 => 0x05, // G
            0x5A => 0x06, // Z
            0x58 => 0x07, // X
            0x43 => 0x08, // C
            0x56 => 0x09, // V
            0x42 => 0x0B, // B
            0x51 => 0x0C, // Q
            0x57 => 0x0D, // W
            0x45 => 0x0E, // E
            0x52 => 0x0F, // R
            0x59 => 0x10, // Y
            0x54 => 0x11, // T
            0x4E => 0x2D, // N
            0x4D => 0x2E, // M
            0x4C => 0x25, // L
            0x4B => 0x28, // K
            0x4A => 0x26, // J
            0x49 => 0x22, // I
            0x55 => 0x20, // U
            0x4F => 0x1F, // O
            0x50 => 0x23, // P
            // Digits
            0x31 => 0x12, // 1
            0x32 => 0x13, // 2
            0x33 => 0x14, // 3
            0x34 => 0x15, // 4
            0x35 => 0x17, // 5
            0x36 => 0x16, // 6
            0x37 => 0x1A, // 7
            0x38 => 0x1C, // 8
            0x39 => 0x19, // 9
            0x30 => 0x1D, // 0
            // Punctuation / OEM
            0xBB => 0x18, // = / +  (kVK_ANSI_Equal)
            0xBD => 0x1B, // - / _  (kVK_ANSI_Minus)
            0xDD => 0x1E, // ] / }  (kVK_ANSI_RightBracket)
            0xDB => 0x21, // [ / {  (kVK_ANSI_LeftBracket)
            0xDE => 0x27, // ' / "  (kVK_ANSI_Quote)
            0xBA => 0x29, // ; / :  (kVK_ANSI_Semicolon)
            0xDC => 0x2A, // \ / |  (kVK_ANSI_Backslash)
            0xBC => 0x2B, // , / <  (kVK_ANSI_Comma)
            0xBF => 0x2C, // / / ?  (kVK_ANSI_Slash)
            0xBE => 0x2F, // . / >  (kVK_ANSI_Period)
            0xC0 => 0x32, // ` / ~  (kVK_ANSI_Grave)
            // Control / whitespace
            0x09 => 0x30, // Tab
            0x20 => 0x31, // Space
            0x08 => 0x33, // Backspace -> kVK_Delete
            0x1B => 0x35, // Escape
            0x0D => 0x24, // Return
            // Modifiers
            0x10 | 0xA0 => 0x38, // Shift / Left Shift
            0xA1 => 0x3C,        // Right Shift
            0x11 | 0xA2 => 0x3B, // Control / Left Control
            0xA3 => 0x3E,        // Right Control
            0x12 | 0xA4 => 0x3A, // Alt (Option) / Left Alt
            0xA5 => 0x3D,        // Right Alt (Right Option)
            0x5B => 0x37,        // Left Win -> Command
            0x5C => 0x36,        // Right Win -> Right Command
            0x14 => 0x39,        // Caps Lock
            // Navigation
            0x25 => 0x7B, // Left Arrow
            0x26 => 0x7E, // Up Arrow
            0x27 => 0x7C, // Right Arrow
            0x28 => 0x7D, // Down Arrow
            0x24 => 0x73, // Home
            0x23 => 0x77, // End
            0x21 => 0x74, // Page Up
            0x22 => 0x79, // Page Down
            0x2D => 0x72, // Insert -> kVK_Help (closest equivalent)
            0x2E => 0x75, // Delete (forward)
            // Function keys
            0x70 => 0x7A, // F1
            0x71 => 0x78, // F2
            0x72 => 0x63, // F3
            0x73 => 0x76, // F4
            0x74 => 0x60, // F5
            0x75 => 0x61, // F6
            0x76 => 0x62, // F7
            0x77 => 0x64, // F8
            0x78 => 0x65, // F9
            0x79 => 0x6D, // F10
            0x7A => 0x67, // F11
            0x7B => 0x6F, // F12
            0x7C => 0x69, // F13
            0x7D => 0x6B, // F14
            0x7E => 0x71, // F15
            0x7F => 0x6A, // F16
            0x80 => 0x40, // F17
            0x81 => 0x4F, // F18
            0x82 => 0x50, // F19
            0x83 => 0x5A, // F20
            _ => return None,
        })
    }

    fn source() -> Result<CGEventSource, String> {
        CGEventSource::new(CGEventSourceStateID::HIDSystemState)
            .map_err(|_| "CGEventSource::new failed".to_string())
    }

    /// Returns the current cursor position via a null CGEvent (which carries the
    /// current HID cursor location per CoreGraphics semantics).
    fn cursor_pos(src: CGEventSource) -> Result<CGPoint, String> {
        CGEvent::new(src)
            .map(|ev| ev.location())
            .map_err(|_| "CGEvent::new (cursor query) failed".to_string())
    }

    pub fn key_vk(vk: u16, key_up: bool) -> Result<(), String> {
        if matches!(selected_backend()?, Backend::VirtualHid) {
            return virtual_hid::key_vk(vk, key_up);
        }
        let cg = vk_to_cg(vk).ok_or_else(|| format!("no macOS key code for VK 0x{vk:02X}"))?;
        let src = source()?;
        let ev = CGEvent::new_keyboard_event(src, cg, !key_up)
            .map_err(|_| "CGEvent::new_keyboard_event failed".to_string())?;
        ev.post(CGEventTapLocation::HID);
        Ok(())
    }

    pub fn mouse_move_rel(dx: i16, dy: i16) -> Result<(), String> {
        if matches!(selected_backend()?, Backend::VirtualHid) {
            return virtual_hid::mouse_move_rel(dx, dy);
        }
        let src = source()?;
        let mut pos = cursor_pos(src.clone())?;
        pos.x += f64::from(dx);
        pos.y += f64::from(dy);
        let ev = CGEvent::new_mouse_event(src, CGEventType::MouseMoved, pos, CGMouseButton::Left)
            .map_err(|_| "CGEvent::new_mouse_event failed".to_string())?;
        ev.set_integer_value_field(EventField::MOUSE_EVENT_DELTA_X, i64::from(dx));
        ev.set_integer_value_field(EventField::MOUSE_EVENT_DELTA_Y, i64::from(dy));
        ev.post(CGEventTapLocation::HID);
        Ok(())
    }

    pub fn mouse_button(button: u8, up: bool) -> Result<(), String> {
        if matches!(selected_backend()?, Backend::VirtualHid) {
            return virtual_hid::mouse_button(button, up);
        }
        let src = source()?;
        let pos = cursor_pos(src.clone())?;
        let (ev_down, ev_up, cg_btn) = match button {
            0 => (
                CGEventType::LeftMouseDown,
                CGEventType::LeftMouseUp,
                CGMouseButton::Left,
            ),
            1 => (
                CGEventType::RightMouseDown,
                CGEventType::RightMouseUp,
                CGMouseButton::Right,
            ),
            2 => (
                CGEventType::OtherMouseDown,
                CGEventType::OtherMouseUp,
                CGMouseButton::Center,
            ),
            _ => return Err(format!("invalid mouse button {button} (want 0-2)")),
        };
        let ev_type = if up { ev_up } else { ev_down };
        let ev = CGEvent::new_mouse_event(src, ev_type, pos, cg_btn)
            .map_err(|_| "CGEvent::new_mouse_event failed".to_string())?;
        ev.post(CGEventTapLocation::HID);
        Ok(())
    }

    mod virtual_hid {
        use std::io::{BufRead, BufReader, Write};
        use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
        use std::sync::{Mutex, MutexGuard, OnceLock};

        static HELPER: OnceLock<Mutex<HelperSession>> = OnceLock::new();

        pub fn key_vk(vk: u16, key_up: bool) -> Result<(), String> {
            let transition = if key_up { "up" } else { "down" };
            helper()?.send(&format!("KEY 0x{vk:04x} {transition}"))
        }

        pub fn mouse_move_rel(dx: i16, dy: i16) -> Result<(), String> {
            helper()?.send(&format!("REL {dx} {dy}"))
        }

        pub fn mouse_button(button: u8, up: bool) -> Result<(), String> {
            let transition = if up { "up" } else { "down" };
            helper()?.send(&format!("BTN {button} {transition}"))
        }

        fn helper() -> Result<MutexGuard<'static, HelperSession>, String> {
            if HELPER.get().is_none() {
                let session = HelperSession::start()?;
                let _ = HELPER.set(Mutex::new(session));
            }
            HELPER
                .get()
                .expect("helper initialized above")
                .lock()
                .map_err(|e| format!("virtual HID helper lock poisoned: {e}"))
        }

        struct HelperSession {
            _child: Child,
            stdin: ChildStdin,
            stdout: BufReader<ChildStdout>,
        }

        impl HelperSession {
            fn start() -> Result<Self, String> {
                let helper_path = std::env::var("EKVM_MACOS_VIRTUAL_HID_HELPER")
                    .unwrap_or_else(|_| "ekvm-virtual-hid-helper".to_string());
                let mut child = Command::new(&helper_path)
                    .arg("stdio")
                    .stdin(Stdio::piped())
                    .stdout(Stdio::piped())
                    .stderr(Stdio::inherit())
                    .spawn()
                    .map_err(|e| {
                        format!(
                            "start macOS virtual HID helper {helper_path:?}: {e}; \
                             build drivers/macos/virtual-hid-helper and set \
                             EKVM_MACOS_VIRTUAL_HID_HELPER to its binary path"
                        )
                    })?;

                let stdin = child
                    .stdin
                    .take()
                    .ok_or_else(|| "virtual HID helper stdin unavailable".to_string())?;
                let stdout = child
                    .stdout
                    .take()
                    .ok_or_else(|| "virtual HID helper stdout unavailable".to_string())?;
                let mut session = Self {
                    _child: child,
                    stdin,
                    stdout: BufReader::new(stdout),
                };
                let ready = session.read_line()?;
                if !ready.starts_with("READY ") {
                    return Err(format!(
                        "virtual HID helper did not report READY, got {ready:?}"
                    ));
                }
                Ok(session)
            }

            fn send(&mut self, line: &str) -> Result<(), String> {
                writeln!(self.stdin, "{line}")
                    .map_err(|e| format!("write virtual HID helper command: {e}"))?;
                self.stdin
                    .flush()
                    .map_err(|e| format!("flush virtual HID helper command: {e}"))?;

                loop {
                    let response = self.read_line()?;
                    if response.starts_with("OK ") || response == "OK" {
                        return Ok(());
                    }
                    if response.starts_with("ERR ") || response == "ERR" {
                        return Err(format!("virtual HID helper rejected {line:?}: {response}"));
                    }
                    if response.is_empty() {
                        return Err("virtual HID helper closed stdout".to_string());
                    }
                }
            }

            fn read_line(&mut self) -> Result<String, String> {
                let mut line = String::new();
                let n = self
                    .stdout
                    .read_line(&mut line)
                    .map_err(|e| format!("read virtual HID helper response: {e}"))?;
                if n == 0 {
                    return Ok(String::new());
                }
                Ok(line.trim_end_matches(&['\r', '\n'][..]).to_string())
            }
        }
    }
}

// Linux

#[cfg(target_os = "linux")]
mod linux {
    use std::sync::{Mutex, MutexGuard, OnceLock};

    use evdev::{
        uinput::{VirtualDevice, VirtualDeviceBuilder},
        AttributeSet, EventType, InputEvent, Key, RelativeAxisType,
    };

    static DEVICE: OnceLock<Mutex<VirtualDevice>> = OnceLock::new();

    fn create_device_inner() -> Result<VirtualDevice, String> {
        let keys = all_inject_keys();
        let mut axes: AttributeSet<RelativeAxisType> = AttributeSet::new();
        axes.insert(RelativeAxisType::REL_X);
        axes.insert(RelativeAxisType::REL_Y);
        VirtualDeviceBuilder::new()
            .map_err(|e| format!("VirtualDeviceBuilder::new: {e}"))?
            .name("ekvm-input-agent")
            .with_keys(&keys)
            .map_err(|e| format!("with_keys: {e}"))?
            .with_relative_axes(&axes)
            .map_err(|e| format!("with_relative_axes: {e}"))?
            .build()
            .map_err(|e| {
                format!(
                    "uinput device build failed: {e} \
                     (is /dev/uinput writable? add user to 'input' or 'uinput' group)"
                )
            })
    }

    fn device() -> Result<MutexGuard<'static, VirtualDevice>, String> {
        if DEVICE.get().is_none() {
            let dev = create_device_inner()?;
            let _ = DEVICE.set(Mutex::new(dev));
        }
        DEVICE
            .get()
            .expect("device initialized above")
            .lock()
            .map_err(|e| format!("device lock poisoned: {e}"))
    }

    /// Windows VK -> Linux evdev Key code.
    fn vk_to_key(vk: u16) -> Option<Key> {
        Some(match vk {
            // Letters
            0x41 => Key::KEY_A,
            0x42 => Key::KEY_B,
            0x43 => Key::KEY_C,
            0x44 => Key::KEY_D,
            0x45 => Key::KEY_E,
            0x46 => Key::KEY_F,
            0x47 => Key::KEY_G,
            0x48 => Key::KEY_H,
            0x49 => Key::KEY_I,
            0x4A => Key::KEY_J,
            0x4B => Key::KEY_K,
            0x4C => Key::KEY_L,
            0x4D => Key::KEY_M,
            0x4E => Key::KEY_N,
            0x4F => Key::KEY_O,
            0x50 => Key::KEY_P,
            0x51 => Key::KEY_Q,
            0x52 => Key::KEY_R,
            0x53 => Key::KEY_S,
            0x54 => Key::KEY_T,
            0x55 => Key::KEY_U,
            0x56 => Key::KEY_V,
            0x57 => Key::KEY_W,
            0x58 => Key::KEY_X,
            0x59 => Key::KEY_Y,
            0x5A => Key::KEY_Z,
            // Digits
            0x30 => Key::KEY_0,
            0x31 => Key::KEY_1,
            0x32 => Key::KEY_2,
            0x33 => Key::KEY_3,
            0x34 => Key::KEY_4,
            0x35 => Key::KEY_5,
            0x36 => Key::KEY_6,
            0x37 => Key::KEY_7,
            0x38 => Key::KEY_8,
            0x39 => Key::KEY_9,
            // Control / whitespace
            0x08 => Key::KEY_BACKSPACE,
            0x09 => Key::KEY_TAB,
            0x0D => Key::KEY_ENTER,
            0x1B => Key::KEY_ESC,
            0x20 => Key::KEY_SPACE,
            // Modifiers
            0x10 | 0xA0 => Key::KEY_LEFTSHIFT,
            0xA1 => Key::KEY_RIGHTSHIFT,
            0x11 | 0xA2 => Key::KEY_LEFTCTRL,
            0xA3 => Key::KEY_RIGHTCTRL,
            0x12 | 0xA4 => Key::KEY_LEFTALT,
            0xA5 => Key::KEY_RIGHTALT,
            0x5B => Key::KEY_LEFTMETA,
            0x5C => Key::KEY_RIGHTMETA,
            0x14 => Key::KEY_CAPSLOCK,
            // Navigation
            0x23 => Key::KEY_END,
            0x24 => Key::KEY_HOME,
            0x21 => Key::KEY_PAGEUP,
            0x22 => Key::KEY_PAGEDOWN,
            0x25 => Key::KEY_LEFT,
            0x26 => Key::KEY_UP,
            0x27 => Key::KEY_RIGHT,
            0x28 => Key::KEY_DOWN,
            0x2D => Key::KEY_INSERT,
            0x2E => Key::KEY_DELETE,
            // Punctuation / OEM
            0xBB => Key::KEY_EQUAL,
            0xBD => Key::KEY_MINUS,
            0xDB => Key::KEY_LEFTBRACE,
            0xDD => Key::KEY_RIGHTBRACE,
            0xDC => Key::KEY_BACKSLASH,
            0xBA => Key::KEY_SEMICOLON,
            0xDE => Key::KEY_APOSTROPHE,
            0xBC => Key::KEY_COMMA,
            0xBE => Key::KEY_DOT,
            0xBF => Key::KEY_SLASH,
            0xC0 => Key::KEY_GRAVE,
            // Function keys
            0x70 => Key::KEY_F1,
            0x71 => Key::KEY_F2,
            0x72 => Key::KEY_F3,
            0x73 => Key::KEY_F4,
            0x74 => Key::KEY_F5,
            0x75 => Key::KEY_F6,
            0x76 => Key::KEY_F7,
            0x77 => Key::KEY_F8,
            0x78 => Key::KEY_F9,
            0x79 => Key::KEY_F10,
            0x7A => Key::KEY_F11,
            0x7B => Key::KEY_F12,
            _ => return None,
        })
    }

    fn all_inject_keys() -> AttributeSet<Key> {
        let mut s = AttributeSet::new();
        for vk in 0u16..=0xFFu16 {
            if let Some(k) = vk_to_key(vk) {
                s.insert(k);
            }
        }
        s.insert(Key::BTN_LEFT);
        s.insert(Key::BTN_RIGHT);
        s.insert(Key::BTN_MIDDLE);
        s
    }

    pub fn key_vk(vk: u16, key_up: bool) -> Result<(), String> {
        let key = vk_to_key(vk).ok_or_else(|| format!("no Linux key code for VK 0x{vk:02X}"))?;
        let value = if key_up { 0i32 } else { 1i32 };
        device()?
            .emit(&[
                InputEvent::new(EventType::KEY, key.code(), value),
                InputEvent::new(EventType::SYNCHRONIZATION, 0, 0),
            ])
            .map_err(|e| format!("emit key: {e}"))
    }

    pub fn mouse_move_rel(dx: i16, dy: i16) -> Result<(), String> {
        device()?
            .emit(&[
                InputEvent::new(
                    EventType::RELATIVE,
                    RelativeAxisType::REL_X.0,
                    i32::from(dx),
                ),
                InputEvent::new(
                    EventType::RELATIVE,
                    RelativeAxisType::REL_Y.0,
                    i32::from(dy),
                ),
                InputEvent::new(EventType::SYNCHRONIZATION, 0, 0),
            ])
            .map_err(|e| format!("emit mouse move: {e}"))
    }

    pub fn mouse_button(button: u8, up: bool) -> Result<(), String> {
        let key = match button {
            0 => Key::BTN_LEFT,
            1 => Key::BTN_RIGHT,
            2 => Key::BTN_MIDDLE,
            _ => return Err(format!("invalid mouse button {button} (want 0-2)")),
        };
        let value = if up { 0i32 } else { 1i32 };
        device()?
            .emit(&[
                InputEvent::new(EventType::KEY, key.code(), value),
                InputEvent::new(EventType::SYNCHRONIZATION, 0, 0),
            ])
            .map_err(|e| format!("emit mouse button: {e}"))
    }
}
