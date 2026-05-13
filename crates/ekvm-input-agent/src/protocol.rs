//! Binary framing for the eKVM input plane (v1 wire stub).
//!
//! Layout: `EKVM` | version_be u16 | msg_type_be u16 | payload_len_be u32 | payload

use std::io::{Read, Write};

pub const MAGIC: &[u8; 4] = b"EKVM";
pub const WIRE_VERSION: u16 = 1;

pub const MSG_PING: u16 = 1;
pub const MSG_PONG: u16 = 2;
pub const MSG_HELLO: u16 = 3;
pub const MSG_HELLO_OK: u16 = 4;
pub const MSG_TEST_VK: u16 = 10;
/// Virtual-key down (payload: `vk` as **u16 LE**, same encoding as `MSG_TEST_VK`).
pub const MSG_KEY_VK_DOWN: u16 = 11;
/// Virtual-key up (payload: `vk` as **u16 LE**).
pub const MSG_KEY_VK_UP: u16 = 12;
/// Relative mouse move (payload: `dx` **i16 LE**, `dy` **i16 LE**).
pub const MSG_MOUSE_MOVE_REL: u16 = 20;
/// Mouse button (payload: `button` **u8** — 0=left, 1=right, 2=middle; `up` **u8** — 0=down, 1=up).
pub const MSG_MOUSE_BUTTON: u16 = 21;
pub const MSG_ERROR: u16 = 255;

const AFTER_MAGIC: usize = 2 + 2 + 4; // version + msg_type + payload_len
const MAX_PAYLOAD: u32 = 1_048_576;

fn read_exact_vec<R: Read>(r: &mut R, n: usize) -> Result<Vec<u8>, String> {
    let mut v = vec![0u8; n];
    r.read_exact(&mut v).map_err(|e| e.to_string())?;
    Ok(v)
}

pub fn read_frame<R: Read>(r: &mut R) -> Result<(u16, u16, Vec<u8>), String> {
    let mut magic = [0u8; 4];
    r.read_exact(&mut magic)
        .map_err(|e| format!("read magic: {e}"))?;
    if &magic != MAGIC {
        return Err(format!(
            "bad magic {:?} (expected {:?})",
            magic, *MAGIC
        ));
    }
    let v = read_exact_vec(r, AFTER_MAGIC)?;
    let version = u16::from_be_bytes([v[0], v[1]]);
    let msg_type = u16::from_be_bytes([v[2], v[3]]);
    let len = u32::from_be_bytes([v[4], v[5], v[6], v[7]]) as usize;
    if len as u32 > MAX_PAYLOAD {
        return Err(format!("payload too large: {len}"));
    }
    let payload = if len == 0 {
        Vec::new()
    } else {
        read_exact_vec(r, len)?
    };
    Ok((version, msg_type, payload))
}

pub fn write_frame<W: Write>(
    w: &mut W,
    version: u16,
    msg_type: u16,
    payload: &[u8],
) -> Result<(), String> {
    if payload.len() as u32 > MAX_PAYLOAD {
        return Err("payload too large".into());
    }
    w.write_all(MAGIC).map_err(|e| e.to_string())?;
    w.write_all(&version.to_be_bytes())
        .map_err(|e| e.to_string())?;
    w.write_all(&msg_type.to_be_bytes())
        .map_err(|e| e.to_string())?;
    w.write_all(&(payload.len() as u32).to_be_bytes())
        .map_err(|e| e.to_string())?;
    w.write_all(payload).map_err(|e| e.to_string())?;
    w.flush().map_err(|e| e.to_string())?;
    Ok(())
}

pub fn write_error<W: Write>(w: &mut W, message: &str) -> Result<(), String> {
    write_frame(w, WIRE_VERSION, MSG_ERROR, message.as_bytes())
}

/// UTF-8 body: `v1`, newline, token line (no newlines inside), newline, `computerId`.
/// Token may be empty only for anonymous hello (open server mode).
pub fn build_hello(token: &str, computer_id: &str) -> Result<Vec<u8>, String> {
    validate_computer_id(computer_id)?;
    if token.len() > 512 {
        return Err("hello token too long (max 512)".into());
    }
    let body = format!("v1\n{token}\n{computer_id}\n");
    Ok(body.into_bytes())
}

pub fn parse_hello_body(raw: &[u8]) -> Result<(String, String), String> {
    let s = std::str::from_utf8(raw).map_err(|_| "hello payload is not valid UTF-8")?;
    let lines: Vec<&str> = s.lines().take(4).collect();
    if lines.first().copied() != Some("v1") {
        return Err("hello: first line must be exactly \"v1\"".into());
    }
    if lines.len() < 3 {
        return Err("hello: expected v1, token line, computerId line".into());
    }
    let token = lines[1].to_string();
    let computer_id = lines[2].trim().to_string();
    validate_computer_id(&computer_id)?;
    Ok((token, computer_id))
}

pub fn validate_computer_id(id: &str) -> Result<(), String> {
    if id.is_empty() {
        return Err("computerId must be non-empty".into());
    }
    if id.len() > 64 {
        return Err("computerId must be at most 64 characters".into());
    }
    if !id
        .chars()
        .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
    {
        return Err(
            "computerId must be [a-zA-Z0-9_-] only (topology computer id)".into(),
        );
    }
    Ok(())
}

pub fn build_hello_ok(computer_id: &str) -> Result<Vec<u8>, String> {
    validate_computer_id(computer_id)?;
    Ok(format!("v1\n{computer_id}\n").into_bytes())
}

pub fn parse_hello_ok_body(raw: &[u8]) -> Result<String, String> {
    let s = std::str::from_utf8(raw).map_err(|_| "hello_ok payload is not valid UTF-8")?;
    let lines: Vec<&str> = s.lines().take(3).collect();
    if lines.first().copied() != Some("v1") {
        return Err("hello_ok: first line must be exactly \"v1\"".into());
    }
    if lines.len() < 2 {
        return Err("hello_ok: missing computerId line".into());
    }
    let computer_id = lines[1].trim().to_string();
    validate_computer_id(&computer_id)?;
    Ok(computer_id)
}

/// 2-byte little-endian Windows virtual-key code (`VK_*`).
pub fn parse_key_vk_payload(msg_name: &str, raw: &[u8]) -> Result<u16, String> {
    if raw.len() != 2 {
        return Err(format!(
            "{msg_name} payload must be 2 bytes (vk u16 LE), got {}",
            raw.len()
        ));
    }
    Ok(u16::from_le_bytes([raw[0], raw[1]]))
}

pub fn build_key_vk_payload(vk: u16) -> [u8; 2] {
    vk.to_le_bytes()
}

/// Relative move in **device pixels** (sign follows Windows: +x right, +y down).
pub fn build_mouse_move_rel(dx: i16, dy: i16) -> [u8; 4] {
    let mut b = [0u8; 4];
    b[0..2].copy_from_slice(&dx.to_le_bytes());
    b[2..4].copy_from_slice(&dy.to_le_bytes());
    b
}

pub fn parse_mouse_move_rel(raw: &[u8]) -> Result<(i16, i16), String> {
    if raw.len() != 4 {
        return Err(format!(
            "MSG_MOUSE_MOVE_REL payload must be 4 bytes (dx, dy i16 LE), got {}",
            raw.len()
        ));
    }
    let dx = i16::from_le_bytes([raw[0], raw[1]]);
    let dy = i16::from_le_bytes([raw[2], raw[3]]);
    Ok((dx, dy))
}

/// `button`: 0 = left, 1 = right, 2 = middle. `up`: false = down, true = up.
pub fn build_mouse_button(button: u8, up: bool) -> [u8; 2] {
    [button, if up { 1 } else { 0 }]
}

pub fn parse_mouse_button(raw: &[u8]) -> Result<(u8, bool), String> {
    if raw.len() != 2 {
        return Err(format!(
            "MSG_MOUSE_BUTTON payload must be 2 bytes (button u8, up u8), got {}",
            raw.len()
        ));
    }
    let button = raw[0];
    if button > 2 {
        return Err(format!("MSG_MOUSE_BUTTON invalid button id {button} (want 0–2)"));
    }
    match raw[1] {
        0 => Ok((button, false)),
        1 => Ok((button, true)),
        v => Err(format!("MSG_MOUSE_BUTTON invalid transition byte {v} (want 0=down, 1=up)")),
    }
}

pub fn parse_test_vk_payload(raw: &[u8]) -> Result<u16, String> {
    parse_key_vk_payload("MSG_TEST_VK", raw)
}

#[cfg(test)]
pub fn build_test_vk_payload(vk: u16) -> [u8; 2] {
    build_key_vk_payload(vk)
}

pub fn token_eq_constant_time(expected: &str, got: &str) -> bool {
    if expected.len() != got.len() {
        return false;
    }
    use subtle::ConstantTimeEq;
    expected.as_bytes().ct_eq(got.as_bytes()).into()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    #[test]
    fn ping_roundtrip() {
        let mut buf = Vec::new();
        write_frame(&mut buf, WIRE_VERSION, MSG_PING, &[]).unwrap();
        let mut c = Cursor::new(buf);
        let (v, t, p) = read_frame(&mut c).unwrap();
        assert_eq!(v, WIRE_VERSION);
        assert_eq!(t, MSG_PING);
        assert!(p.is_empty());
    }

    #[test]
    fn bad_magic_fails() {
        let mut c = Cursor::new(b"XXXX\x00\x01\x00\x01\x00\x00\x00\x00".to_vec());
        assert!(read_frame(&mut c).is_err());
    }

    #[test]
    fn hello_ok_roundtrip() {
        let raw = build_hello_ok("pc").unwrap();
        assert_eq!(parse_hello_ok_body(&raw).unwrap(), "pc");
    }

    #[test]
    fn hello_roundtrip() {
        let raw = build_hello("sekrit", "pc").unwrap();
        let (tok, id) = parse_hello_body(&raw).unwrap();
        assert_eq!(tok, "sekrit");
        assert_eq!(id, "pc");
    }

    #[test]
    fn mouse_move_rel_roundtrip() {
        let b = build_mouse_move_rel(-3, 42);
        assert_eq!(parse_mouse_move_rel(&b).unwrap(), (-3, 42));
    }

    #[test]
    fn mouse_button_roundtrip() {
        let b = build_mouse_button(1, true);
        assert_eq!(parse_mouse_button(&b).unwrap(), (1, true));
    }

    #[test]
    fn test_vk_roundtrip() {
        let b = build_test_vk_payload(0x41);
        assert_eq!(parse_test_vk_payload(&b).unwrap(), 0x41);
        assert_eq!(parse_key_vk_payload("MSG_KEY_VK_DOWN", &b).unwrap(), 0x41);
    }

    #[test]
    fn token_ct_never_panics_on_length_mismatch() {
        assert!(!token_eq_constant_time("abc", "ab"));
        assert!(token_eq_constant_time("x", "x"));
    }
}
