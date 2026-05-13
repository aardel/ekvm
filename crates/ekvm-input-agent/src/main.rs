//! eKVM input agent — first-party peer for Phase 3 (native KB/mouse plane).
//!
//! `serve`: TCP or TLS (PEM) + wire v1. Optional shared token.
//! `ping` / `inject-test` / `mouse-test`: client utilities.

mod inject;
mod protocol;
mod session;
mod tls;

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::Path;
use std::sync::Arc;
use std::time::Duration;

use rustls::pki_types::ServerName;
use rustls::{ClientConnection, ServerConnection};
use rustls::StreamOwned;

const DEFAULT_BIND: &str = "127.0.0.1:19735";

fn install_rustls_crypto() {
    static INIT: std::sync::OnceLock<()> = std::sync::OnceLock::new();
    INIT.get_or_init(|| {
        rustls::crypto::ring::default_provider()
            .install_default()
            .expect("install rustls ring crypto provider");
    });
}

fn usage() -> ! {
    eprintln!(
        "ekvm-input-agent — eKVM native input peer (Phase 3)\n\
         \n\
         Usage:\n\
           ekvm-input-agent probe\n\
           ekvm-input-agent serve [--bind ADDR] [--token SECRET] [--tls-cert PEM] [--tls-key PEM]\n\
           ekvm-input-agent ping [--token SECRET] [--peer ID] [--tls] [ADDR:PORT]\n\
           ekvm-input-agent inject-test [--token SECRET] [--peer ID] [--tls] [--mode tap|down|up] --vk HEX [ADDR:PORT]\n\
           ekvm-input-agent mouse-test [--token SECRET] [--peer ID] [--tls] (--dx N --dy M | --button left|right|middle (--down|--up)) [ADDR:PORT]\n\
         \n\
         TLS: give both --tls-cert and --tls-key (PEM). Clients use --tls (insecure verify for dev).\n\
         Wire v{}.\n",
        protocol::WIRE_VERSION
    );
    std::process::exit(2);
}

fn main() {
    install_rustls_crypto();
    let mut args = std::env::args().skip(1);
    let cmd = args.next().unwrap_or_default();
    match cmd.as_str() {
        "probe" => cmd_probe(),
        "serve" => cmd_serve(&mut args),
        "ping" => {
            if let Err(e) = cmd_ping(&mut args) {
                eprintln!("error: {e}");
                std::process::exit(1);
            }
        }
        "inject-test" => {
            if let Err(e) = cmd_inject_test(&mut args) {
                eprintln!("error: {e}");
                std::process::exit(1);
            }
        }
        "mouse-test" => {
            if let Err(e) = cmd_mouse_test(&mut args) {
                eprintln!("error: {e}");
                std::process::exit(1);
            }
        }
        "" | "-h" | "--help" | "help" => usage(),
        other => {
            eprintln!("unknown command {other:?}");
            usage();
        }
    }
}

fn cmd_probe() {
    println!("ekvm-input-agent {}", env!("CARGO_PKG_VERSION"));
    println!("wire_protocol_version {}", protocol::WIRE_VERSION);
    println!("os {}", std::env::consts::OS);
    println!("arch {}", std::env::consts::ARCH);
    println!("family {}", std::env::consts::FAMILY);
    println!("inject_backend {}", inject::INJECT_BACKEND);
}

struct ServeOptions {
    bind: String,
    token: Option<String>,
    tls_cert: Option<String>,
    tls_key: Option<String>,
}

fn parse_serve_options(rest: &mut impl Iterator<Item = String>) -> ServeOptions {
    let mut bind = DEFAULT_BIND.to_string();
    let mut token_cli: Option<String> = None;
    let mut tls_cert: Option<String> = None;
    let mut tls_key: Option<String> = None;
    while let Some(a) = rest.next() {
        if a == "--bind" {
            bind = rest
                .next()
                .unwrap_or_else(|| {
                    eprintln!("error: --bind requires ADDR:PORT");
                    std::process::exit(2);
                });
        } else if a == "--token" {
            token_cli = Some(rest.next().unwrap_or_else(|| {
                eprintln!("error: --token requires a value");
                std::process::exit(2);
            }));
        } else if a == "--tls-cert" {
            tls_cert = Some(rest.next().unwrap_or_else(|| {
                eprintln!("error: --tls-cert requires a path");
                std::process::exit(2);
            }));
        } else if a == "--tls-key" {
            tls_key = Some(rest.next().unwrap_or_else(|| {
                eprintln!("error: --tls-key requires a path");
                std::process::exit(2);
            }));
        } else {
            eprintln!("unknown flag {a:?}");
            usage();
        }
    }
    let token = token_cli
        .or_else(|| std::env::var("EKVM_INPUT_AGENT_TOKEN").ok())
        .filter(|s| !s.is_empty());
    ServeOptions {
        bind,
        token,
        tls_cert,
        tls_key,
    }
}

fn cmd_serve(rest: &mut impl Iterator<Item = String>) {
    let opts = parse_serve_options(rest);
    let addr: SocketAddr = match opts.bind.parse() {
        Ok(a) => a,
        Err(e) => {
            eprintln!("error: bad bind address {:?}: {e}", opts.bind);
            std::process::exit(2);
        }
    };

    let tls_cfg: Option<Arc<rustls::ServerConfig>> = match (&opts.tls_cert, &opts.tls_key) {
        (None, None) => None,
        (Some(c), Some(k)) => Some(
            tls::load_server_config(Path::new(c), Path::new(k))
                .unwrap_or_else(|e| {
                    eprintln!("error: TLS: {e}");
                    std::process::exit(1);
                }),
        ),
        _ => {
            eprintln!("error: specify both --tls-cert and --tls-key, or neither");
            std::process::exit(2);
        }
    };

    let listener = match TcpListener::bind(addr) {
        Ok(l) => l,
        Err(e) => {
            eprintln!("error: bind {addr}: {e}");
            std::process::exit(1);
        }
    };
    listener
        .set_nonblocking(false)
        .expect("set_nonblocking(false)");

    if let Some(ref t) = opts.token {
        eprintln!(
            "ekvm-input-agent: listening on {addr} wire v{} auth=token ({} byte(s)) tls={}",
            protocol::WIRE_VERSION,
            t.len(),
            tls_cfg.is_some()
        );
    } else {
        eprintln!(
            "ekvm-input-agent: listening on {addr} wire v{} auth=anonymous DEV tls={}",
            protocol::WIRE_VERSION,
            tls_cfg.is_some()
        );
    }

    let token_arc = opts.token.clone();
    for stream in listener.incoming() {
        match stream {
            Ok(mut tcp) => {
                let _ = tcp.set_read_timeout(Some(Duration::from_secs(120)));
                let _ = tcp.set_write_timeout(Some(Duration::from_secs(120)));
                let tok = token_arc.as_deref();
                let res = if let Some(ref scfg) = tls_cfg {
                    let conn = match ServerConnection::new(Arc::clone(scfg)) {
                        Ok(c) => c,
                        Err(e) => {
                            eprintln!("ServerConnection: {e}");
                            continue;
                        }
                    };
                    let mut tls = StreamOwned::new(conn, tcp);
                    handle_client(&mut tls, tok)
                } else {
                    handle_client(&mut tcp, tok)
                };
                if let Err(e) = res {
                    eprintln!("client error: {e}");
                }
            }
            Err(e) => eprintln!("accept error: {e}"),
        }
    }
}

fn parse_host_port(addr: &str) -> Result<(&str, u16), String> {
    let (h, p) = addr
        .rsplit_once(':')
        .ok_or_else(|| format!("expected host:port, got {addr:?}"))?;
    let port: u16 = p
        .parse()
        .map_err(|_| format!("invalid port in {addr:?}"))?;
    Ok((h, port))
}

fn server_name_from_host(host: &str) -> Result<ServerName<'static>, String> {
    if let Ok(ip) = host.parse::<std::net::IpAddr>() {
        return Ok(ServerName::IpAddress(ip.into()));
    }
    ServerName::try_from(host.to_string()).map_err(|e| format!("invalid server name: {e:?}"))
}

fn cmd_ping(rest: &mut impl Iterator<Item = String>) -> Result<(), String> {
    let (addr, token, peer, use_tls) = parse_ping_options(rest)?;
    let (host, _port) = parse_host_port(&addr)?;

    let tcp = TcpStream::connect(&addr).map_err(|e| format!("connect {addr}: {e}"))?;
    tcp.set_read_timeout(Some(Duration::from_secs(10)))
        .map_err(|e| e.to_string())?;
    tcp.set_write_timeout(Some(Duration::from_secs(10)))
        .map_err(|e| e.to_string())?;

    if use_tls {
        let client_cfg = tls::make_insecure_client_config()?;
        let sn = server_name_from_host(host)?;
        let conn = ClientConnection::new(client_cfg, sn)
            .map_err(|e| format!("ClientConnection: {e}"))?;
        let mut tls = StreamOwned::new(conn, tcp);
        handshake_hello_and_ping(&mut tls, token.as_deref(), &peer)?;
    } else {
        let mut plain = tcp;
        handshake_hello_and_ping(&mut plain, token.as_deref(), &peer)?;
    }
    Ok(())
}

fn cmd_inject_test(rest: &mut impl Iterator<Item = String>) -> Result<(), String> {
    let (addr, token, peer, use_tls, vk, kind) = parse_inject_options(rest)?;
    let (host, _port) = parse_host_port(&addr)?;
    let tcp = TcpStream::connect(&addr).map_err(|e| format!("connect {addr}: {e}"))?;
    tcp.set_read_timeout(Some(Duration::from_secs(10)))
        .map_err(|e| e.to_string())?;
    tcp.set_write_timeout(Some(Duration::from_secs(10)))
        .map_err(|e| e.to_string())?;

    if use_tls {
        let client_cfg = tls::make_insecure_client_config()?;
        let sn = server_name_from_host(host)?;
        let conn = ClientConnection::new(client_cfg, sn)
            .map_err(|e| format!("ClientConnection: {e}"))?;
        let mut tls = StreamOwned::new(conn, tcp);
        inject_after_hello(&mut tls, token.as_deref(), &peer, vk, kind)?;
    } else {
        let mut plain = tcp;
        inject_after_hello(&mut plain, token.as_deref(), &peer, vk, kind)?;
    }
    Ok(())
}

#[derive(Clone, Copy, Debug)]
enum MouseTestOp {
    Move { dx: i16, dy: i16 },
    Btn { button: u8, up: bool },
}

fn cmd_mouse_test(rest: &mut impl Iterator<Item = String>) -> Result<(), String> {
    let (addr, token, peer, use_tls, op) = parse_mouse_test_options(rest)?;
    let (host, _port) = parse_host_port(&addr)?;
    let tcp = TcpStream::connect(&addr).map_err(|e| format!("connect {addr}: {e}"))?;
    tcp.set_read_timeout(Some(Duration::from_secs(10)))
        .map_err(|e| e.to_string())?;
    tcp.set_write_timeout(Some(Duration::from_secs(10)))
        .map_err(|e| e.to_string())?;

    if use_tls {
        let client_cfg = tls::make_insecure_client_config()?;
        let sn = server_name_from_host(host)?;
        let conn = ClientConnection::new(client_cfg, sn)
            .map_err(|e| format!("ClientConnection: {e}"))?;
        let mut tls = StreamOwned::new(conn, tcp);
        mouse_after_hello(&mut tls, token.as_deref(), &peer, op)?;
    } else {
        let mut plain = tcp;
        mouse_after_hello(&mut plain, token.as_deref(), &peer, op)?;
    }
    Ok(())
}

fn client_require_hello_ok<S: Read + Write>(
    stream: &mut S,
    token: &str,
    peer: &str,
) -> Result<(), String> {
    let body = protocol::build_hello(token, peer)?;
    protocol::write_frame(
        stream,
        protocol::WIRE_VERSION,
        protocol::MSG_HELLO,
        &body,
    )?;
    let (ver, msg_type, payload) = protocol::read_frame(stream)?;
    if ver != protocol::WIRE_VERSION {
        return Err(format!("unexpected wire version {ver}"));
    }
    if msg_type == protocol::MSG_ERROR {
        return Err(format!(
            "server error: {}",
            String::from_utf8_lossy(&payload)
        ));
    }
    if msg_type != protocol::MSG_HELLO_OK {
        return Err(format!("expected HELLO_OK, got {msg_type}"));
    }
    let ack = protocol::parse_hello_ok_body(&payload)?;
    if ack != peer {
        return Err("HELLO_OK peer mismatch".into());
    }
    Ok(())
}

fn mouse_after_hello<S: Read + Write>(
    stream: &mut S,
    token: Option<&str>,
    peer: &str,
    op: MouseTestOp,
) -> Result<(), String> {
    let sec = token.ok_or_else(|| {
        "mouse-test requires --token (or EKVM_INPUT_AGENT_TOKEN)".to_string()
    })?;
    client_require_hello_ok(stream, sec, peer)?;
    match op {
        MouseTestOp::Move { dx, dy } => {
            let pl = protocol::build_mouse_move_rel(dx, dy);
            protocol::write_frame(
                stream,
                protocol::WIRE_VERSION,
                protocol::MSG_MOUSE_MOVE_REL,
                &pl[..],
            )?;
            println!("sent MSG_MOUSE_MOVE_REL dx={dx} dy={dy}");
        }
        MouseTestOp::Btn { button, up } => {
            let pl = protocol::build_mouse_button(button, up);
            protocol::write_frame(
                stream,
                protocol::WIRE_VERSION,
                protocol::MSG_MOUSE_BUTTON,
                &pl[..],
            )?;
            let name = match button {
                0 => "left",
                1 => "right",
                2 => "middle",
                _ => "?",
            };
            println!(
                "sent MSG_MOUSE_BUTTON {name} {}",
                if up { "up" } else { "down" }
            );
        }
    }
    Ok(())
}

#[derive(Clone, Copy, Debug, Default)]
enum InjectWireKind {
    /// Legacy single message: down+up in the agent (`MSG_TEST_VK`).
    #[default]
    Tap,
    KeyDown,
    KeyUp,
}

fn inject_after_hello<S: Read + Write>(
    stream: &mut S,
    token: Option<&str>,
    peer: &str,
    vk: u16,
    kind: InjectWireKind,
) -> Result<(), String> {
    let sec = token.ok_or_else(|| {
        "inject-test requires --token (or EKVM_INPUT_AGENT_TOKEN)".to_string()
    })?;
    client_require_hello_ok(stream, sec, peer)?;

    let pl = protocol::build_key_vk_payload(vk);
    let (inject_msg, label) = match kind {
        InjectWireKind::Tap => (protocol::MSG_TEST_VK, "MSG_TEST_VK"),
        InjectWireKind::KeyDown => (protocol::MSG_KEY_VK_DOWN, "MSG_KEY_VK_DOWN"),
        InjectWireKind::KeyUp => (protocol::MSG_KEY_VK_UP, "MSG_KEY_VK_UP"),
    };
    protocol::write_frame(
        stream,
        protocol::WIRE_VERSION,
        inject_msg,
        &pl[..],
    )?;
    println!("sent {label} vk=0x{vk:04x}");
    Ok(())
}

fn handshake_hello_and_ping<S: Read + Write>(
    stream: &mut S,
    token: Option<&str>,
    peer: &str,
) -> Result<(), String> {
    if let Some(sec) = token {
        let body = protocol::build_hello(sec, peer)?;
        protocol::write_frame(
            stream,
            protocol::WIRE_VERSION,
            protocol::MSG_HELLO,
            &body,
        )?;
        let (ver, msg_type, payload) = protocol::read_frame(stream)?;
        if ver != protocol::WIRE_VERSION {
            return Err(format!("unexpected wire version {ver}"));
        }
        if msg_type == protocol::MSG_ERROR {
            return Err(format!(
                "server error: {}",
                String::from_utf8_lossy(&payload)
            ));
        }
        if msg_type != protocol::MSG_HELLO_OK {
            return Err(format!("expected HELLO_OK ({}), got {msg_type}", protocol::MSG_HELLO_OK));
        }
        let ack_peer = protocol::parse_hello_ok_body(&payload)?;
        if ack_peer != peer {
            return Err(format!(
                "HELLO_OK peer mismatch: sent {peer:?}, got {ack_peer:?}"
            ));
        }
    }

    protocol::write_frame(
        stream,
        protocol::WIRE_VERSION,
        protocol::MSG_PING,
        &[],
    )?;
    let (ver, msg_type, payload) = protocol::read_frame(stream)?;
    if msg_type == protocol::MSG_ERROR {
        return Err(format!(
            "server error: {}",
            String::from_utf8_lossy(&payload)
        ));
    }
    if ver != protocol::WIRE_VERSION {
        return Err(format!("unexpected wire version {ver}"));
    }
    if msg_type != protocol::MSG_PONG {
        return Err(format!(
            "expected PONG ({}), got {msg_type}",
            protocol::MSG_PONG
        ));
    }
    println!(
        "ok wire_version={ver} msg_type={msg_type} payload_len={}",
        payload.len()
    );
    Ok(())
}

fn parse_ping_options(
    rest: &mut impl Iterator<Item = String>,
) -> Result<(String, Option<String>, String, bool), String> {
    let mut token: Option<String> = None;
    let mut peer = "dev_peer".to_string();
    let mut addr: Option<String> = None;
    let mut use_tls = false;
    while let Some(a) = rest.next() {
        match a.as_str() {
            "--token" => {
                token = Some(
                    rest.next()
                        .ok_or_else(|| "--token requires a value".to_string())?,
                );
            }
            "--peer" => {
                peer = rest
                    .next()
                    .ok_or_else(|| "--peer requires a computer id".to_string())?;
                protocol::validate_computer_id(&peer)?;
            }
            "--tls" => use_tls = true,
            s if !s.starts_with('-') => {
                if addr.is_some() {
                    return Err("multiple ADDR arguments".into());
                }
                addr = Some(s.to_string());
            }
            other => return Err(format!("unknown argument {other:?}")),
        }
    }
    let addr = addr.unwrap_or_else(|| DEFAULT_BIND.to_string());
    let token = token
        .or_else(|| std::env::var("EKVM_INPUT_AGENT_TOKEN").ok())
        .filter(|s| !s.is_empty());
    Ok((addr, token, peer, use_tls))
}

fn parse_inject_options(
    rest: &mut impl Iterator<Item = String>,
) -> Result<(String, Option<String>, String, bool, u16, InjectWireKind), String> {
    let mut token: Option<String> = None;
    let mut peer = "dev_peer".to_string();
    let mut addr: Option<String> = None;
    let mut use_tls = false;
    let mut vk: Option<u16> = None;
    let mut kind = InjectWireKind::Tap;
    while let Some(a) = rest.next() {
        match a.as_str() {
            "--token" => {
                token = Some(
                    rest.next()
                        .ok_or_else(|| "--token requires a value".to_string())?,
                );
            }
            "--peer" => {
                peer = rest
                    .next()
                    .ok_or_else(|| "--peer requires a computer id".to_string())?;
                protocol::validate_computer_id(&peer)?;
            }
            "--tls" => use_tls = true,
            "--mode" => {
                let m = rest
                    .next()
                    .ok_or_else(|| "--mode requires tap|down|up".to_string())?;
                kind = match m.to_ascii_lowercase().as_str() {
                    "tap" => InjectWireKind::Tap,
                    "down" => InjectWireKind::KeyDown,
                    "up" => InjectWireKind::KeyUp,
                    _ => {
                        return Err(format!(
                            "--mode must be tap|down|up (got {m:?})"
                        ));
                    }
                };
            }
            "--vk" => {
                let raw = rest
                    .next()
                    .ok_or_else(|| "--vk requires hex like 0x41 or 41".to_string())?;
                let raw = raw.trim();
                let n = if let Some(stripped) = raw.strip_prefix("0x").or_else(|| raw.strip_prefix("0X")) {
                    u16::from_str_radix(stripped, 16)
                } else {
                    raw.parse::<u16>()
                }
                .map_err(|_| format!("bad --vk {raw:?}"))?;
                vk = Some(n);
            }
            s if !s.starts_with('-') => {
                if addr.is_some() {
                    return Err("multiple ADDR arguments".into());
                }
                addr = Some(s.to_string());
            }
            other => return Err(format!("unknown argument {other:?}")),
        }
    }
    let addr = addr.unwrap_or_else(|| DEFAULT_BIND.to_string());
    let token = token
        .or_else(|| std::env::var("EKVM_INPUT_AGENT_TOKEN").ok())
        .filter(|s| !s.is_empty());
    let vk = vk.ok_or_else(|| "--vk is required".to_string())?;
    Ok((addr, token, peer, use_tls, vk, kind))
}

fn parse_mouse_test_options(
    rest: &mut impl Iterator<Item = String>,
) -> Result<(String, Option<String>, String, bool, MouseTestOp), String> {
    let mut token: Option<String> = None;
    let mut peer = "dev_peer".to_string();
    let mut addr: Option<String> = None;
    let mut use_tls = false;
    let mut dx: Option<i16> = None;
    let mut dy: Option<i16> = None;
    let mut button: Option<String> = None;
    let mut saw_down = false;
    let mut saw_up = false;

    while let Some(a) = rest.next() {
        match a.as_str() {
            "--token" => {
                token = Some(
                    rest.next()
                        .ok_or_else(|| "--token requires a value".to_string())?,
                );
            }
            "--peer" => {
                peer = rest
                    .next()
                    .ok_or_else(|| "--peer requires a computer id".to_string())?;
                protocol::validate_computer_id(&peer)?;
            }
            "--tls" => use_tls = true,
            "--dx" => {
                let raw = rest
                    .next()
                    .ok_or_else(|| "--dx requires an integer".to_string())?;
                dx = Some(
                    raw.parse::<i16>()
                        .map_err(|_| format!("bad --dx {raw:?}"))?,
                );
            }
            "--dy" => {
                let raw = rest
                    .next()
                    .ok_or_else(|| "--dy requires an integer".to_string())?;
                dy = Some(
                    raw.parse::<i16>()
                        .map_err(|_| format!("bad --dy {raw:?}"))?,
                );
            }
            "--button" => {
                button = Some(
                    rest.next()
                        .ok_or_else(|| "--button requires left|right|middle".to_string())?,
                );
            }
            "--down" => saw_down = true,
            "--up" => saw_up = true,
            s if !s.starts_with('-') => {
                if addr.is_some() {
                    return Err("multiple ADDR arguments".into());
                }
                addr = Some(s.to_string());
            }
            other => return Err(format!("unknown argument {other:?}")),
        }
    }

    let addr = addr.unwrap_or_else(|| DEFAULT_BIND.to_string());
    let token = token
        .or_else(|| std::env::var("EKVM_INPUT_AGENT_TOKEN").ok())
        .filter(|s| !s.is_empty());

    let move_mode = dx.is_some() || dy.is_some();
    let btn_mode = button.is_some() || saw_down || saw_up;
    if move_mode && btn_mode {
        return Err(
            "mouse-test: use either (--dx and --dy) or (--button with --down|--up), not both"
                .into(),
        );
    }

    let op = if move_mode {
        let x = dx.ok_or_else(|| "mouse-test: --dx is required when using --dy".to_string())?;
        let y = dy.ok_or_else(|| "mouse-test: --dy is required when using --dx".to_string())?;
        MouseTestOp::Move { dx: x, dy: y }
    } else if button.is_some() || saw_down || saw_up {
        let bname = button.ok_or_else(|| {
            "mouse-test: --button left|right|middle is required with --down or --up".to_string()
        })?;
        let bid = match bname.to_ascii_lowercase().as_str() {
            "left" => 0u8,
            "right" => 1u8,
            "middle" => 2u8,
            _ => {
                return Err(format!(
                    "--button must be left|right|middle (got {bname:?})"
                ));
            }
        };
        if saw_down == saw_up {
            return Err("mouse-test: use exactly one of --down or --up with --button".into());
        }
        MouseTestOp::Btn {
            button: bid,
            up: saw_up,
        }
    } else {
        return Err(
            "mouse-test: specify --dx and --dy, or --button with --down or --up".into(),
        );
    };

    Ok((addr, token, peer, use_tls, op))
}

fn handle_client<S: Read + Write>(stream: &mut S, auth_token: Option<&str>) -> Result<(), String> {
    let auth_required = auth_token.map(|s| !s.is_empty()).unwrap_or(false);

    let (ver, msg_type, payload) = protocol::read_frame(stream)?;
    if ver != protocol::WIRE_VERSION {
        protocol::write_error(
            stream,
            &format!("unsupported wire version {ver} (want {})", protocol::WIRE_VERSION),
        )?;
        return Err(format!("client wire version {ver}"));
    }

    if !auth_required {
        match handle_first_message_open_mode(stream, msg_type, &payload) {
            Ok(()) => {}
            Err(e) => return Err(e),
        }
        return session::run_session_loop(stream);
    }

    if msg_type != protocol::MSG_HELLO {
        protocol::write_error(
            stream,
            "HELLO must be the first frame when the server token is set",
        )?;
        return Err("client did not send HELLO first".into());
    }

    let (got_token, computer_id) = protocol::parse_hello_body(&payload)?;
    let expected = auth_token.expect("auth_required implies token is set");
    if !protocol::token_eq_constant_time(expected, &got_token) {
        protocol::write_error(stream, "invalid token")?;
        return Err("invalid token".into());
    }

    let hello_ok = protocol::build_hello_ok(&computer_id)?;
    protocol::write_frame(
        stream,
        protocol::WIRE_VERSION,
        protocol::MSG_HELLO_OK,
        &hello_ok,
    )?;

    eprintln!("session peer_id={computer_id} (authenticated)");
    session::run_session_loop(stream)
}

fn handle_first_message_open_mode<S: Read + Write>(
    stream: &mut S,
    msg_type: u16,
    payload: &[u8],
) -> Result<(), String> {
    match msg_type {
        protocol::MSG_PING => {
            protocol::write_frame(
                stream,
                protocol::WIRE_VERSION,
                protocol::MSG_PONG,
                b"pong",
            )?;
            eprintln!("anonymous PING (dev mode)");
            Ok(())
        }
        protocol::MSG_HELLO => {
            let (_tok, computer_id) = protocol::parse_hello_body(payload)?;
            let hello_ok = protocol::build_hello_ok(&computer_id)?;
            protocol::write_frame(
                stream,
                protocol::WIRE_VERSION,
                protocol::MSG_HELLO_OK,
                &hello_ok,
            )?;
            eprintln!("session peer_id={computer_id} (anonymous hello, dev mode)");
            Ok(())
        }
        other => {
            protocol::write_error(
                stream,
                &format!(
                    "first frame must be PING ({}) or HELLO ({}) in anonymous dev mode, got {other}",
                    protocol::MSG_PING,
                    protocol::MSG_HELLO
                ),
            )?;
            Err(format!("unexpected first message type {other}"))
        }
    }
}
