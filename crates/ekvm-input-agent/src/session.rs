//! Post-authentication message loop (PING, test inject, …).

use std::io::{Read, Write};

use crate::inject;
use crate::protocol;

pub fn looks_like_eof(err: &str) -> bool {
    let l = err.to_lowercase();
    l.contains("unexpected eof")
        || l.contains("failed to fill whole buffer")
        || l.contains("connection reset")
}

pub fn run_session_loop<S: Read + Write>(stream: &mut S) -> Result<(), String> {
    loop {
        match protocol::read_frame(stream) {
            Err(e) if looks_like_eof(&e) => return Ok(()),
            Err(e) => return Err(e),
            Ok((ver, msg_type, payload)) => {
                if ver != protocol::WIRE_VERSION {
                    protocol::write_error(
                        stream,
                        &format!("unsupported wire version {ver}"),
                    )?;
                    return Err(format!("wire version {ver}"));
                }
                match msg_type {
                    protocol::MSG_PING => {
                        protocol::write_frame(
                            stream,
                            protocol::WIRE_VERSION,
                            protocol::MSG_PONG,
                            b"pong",
                        )?;
                    }
                    protocol::MSG_TEST_VK => {
                        let vk = protocol::parse_test_vk_payload(&payload)?;
                        inject::tap_virtual_key(vk)?;
                    }
                    protocol::MSG_KEY_VK_DOWN => {
                        let vk = protocol::parse_key_vk_payload("MSG_KEY_VK_DOWN", &payload)?;
                        inject::key_virtual_key(vk, false)?;
                    }
                    protocol::MSG_KEY_VK_UP => {
                        let vk = protocol::parse_key_vk_payload("MSG_KEY_VK_UP", &payload)?;
                        inject::key_virtual_key(vk, true)?;
                    }
                    protocol::MSG_MOUSE_MOVE_REL => {
                        let (dx, dy) = protocol::parse_mouse_move_rel(&payload)?;
                        inject::mouse_move_rel(dx, dy)?;
                    }
                    protocol::MSG_MOUSE_BUTTON => {
                        let (button, up) = protocol::parse_mouse_button(&payload)?;
                        inject::mouse_button(button, up)?;
                    }
                    other => {
                        protocol::write_error(
                            stream,
                            &format!("unknown message type {other}"),
                        )?;
                        return Err(format!("unknown message type {other}"));
                    }
                }
            }
        }
    }
}
