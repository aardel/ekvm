"""Wire v1 client for ``ekvm-input-agent`` (HELLO, PING, keyboard VK, relative mouse).

Used after monitor switching for a lightweight notify (HELLO + PING) and by the
``ekvm director`` command (via ``InputAgentSession``) to stream input to a peer.
"""

from __future__ import annotations

import socket
import ssl
import struct
import sys
from types import TracebackType
from typing import Literal

from ekvm.config import InputAgentTarget, Topology

_MAGIC = b"EKVM"
_WIRE_VERSION = 1
_MSG_PING = 1
_MSG_PONG = 2
_MSG_HELLO = 3
_MSG_HELLO_OK = 4
_MSG_TEST_VK = 10
_MSG_KEY_VK_DOWN = 11
_MSG_KEY_VK_UP = 12
_MSG_MOUSE_MOVE_REL = 20
_MSG_MOUSE_BUTTON = 21
_MSG_ERROR = 255


def _read_exact(sock: socket.socket | ssl.SSLSocket, n: int) -> bytes:
    out = bytearray()
    while len(out) < n:
        chunk = sock.recv(n - len(out))
        if not chunk:
            raise OSError("connection closed before frame completed")
        out.extend(chunk)
    return bytes(out)


def _write_frame(
    sock: socket.socket | ssl.SSLSocket, msg_type: int, payload: bytes
) -> None:
    if len(payload) > 1_048_576:
        raise ValueError("payload too large")
    header = struct.pack(
        ">4sHHI", _MAGIC, _WIRE_VERSION, msg_type, len(payload)
    )
    sock.sendall(header + payload)


def _read_frame(sock: socket.socket | ssl.SSLSocket) -> tuple[int, int, bytes]:
    magic = _read_exact(sock, 4)
    if magic != _MAGIC:
        raise OSError(f"bad wire magic {magic!r}")
    rest = _read_exact(sock, 8)
    version, msg_type, plen = struct.unpack(">HHI", rest)
    payload = _read_exact(sock, plen) if plen else b""
    return version, msg_type, payload


def _parse_hello_ok(payload: bytes) -> str:
    s = payload.decode("utf-8", errors="strict")
    lines = s.splitlines()
    if not lines or lines[0] != "v1":
        raise OSError("HELLO_OK: expected v1 first line")
    if len(lines) < 2:
        raise OSError("HELLO_OK: missing peer line")
    return lines[1].strip()


def _token_hello_ok(sock: socket.socket | ssl.SSLSocket, target: InputAgentTarget) -> None:
    if not target.token:
        return
    body = f"v1\n{target.token}\n{target.peer_id}\n".encode("utf-8")
    _write_frame(sock, _MSG_HELLO, body)
    ver, msg_type, payload = _read_frame(sock)
    if ver != _WIRE_VERSION:
        raise OSError(f"unexpected wire version {ver}")
    if msg_type == _MSG_ERROR:
        raise OSError(f"server error: {payload.decode('utf-8', errors='replace')}")
    if msg_type != _MSG_HELLO_OK:
        raise OSError(f"expected HELLO_OK ({_MSG_HELLO_OK}), got {msg_type}")
    ack = _parse_hello_ok(payload)
    if ack != target.peer_id:
        raise OSError(f"HELLO_OK peer mismatch: expected {target.peer_id!r}, got {ack!r}")


def _ping_pong(sock: socket.socket | ssl.SSLSocket) -> None:
    _write_frame(sock, _MSG_PING, b"")
    ver, msg_type, payload = _read_frame(sock)
    if msg_type == _MSG_ERROR:
        raise OSError(f"server error: {payload.decode('utf-8', errors='replace')}")
    if ver != _WIRE_VERSION:
        raise OSError(f"unexpected wire version {ver}")
    if msg_type != _MSG_PONG:
        raise OSError(f"expected PONG ({_MSG_PONG}), got {msg_type}")


def _handshake_hello_and_ping(sock: socket.socket | ssl.SSLSocket, target: InputAgentTarget) -> None:
    """HELLO (when token is set) then PING/PONG — used for post-switch liveness checks."""

    _token_hello_ok(sock, target)
    _ping_pong(sock)


def _enter_command_session(sock: socket.socket | ssl.SSLSocket, target: InputAgentTarget) -> None:
    """Match agent session entry: token mode = HELLO first; anonymous = first PING."""

    if target.token:
        _token_hello_ok(sock, target)
    else:
        _ping_pong(sock)


def _wrap_tls(sock: socket.socket, server_hostname: str) -> ssl.SSLSocket:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx.wrap_socket(sock, server_hostname=server_hostname)


class InputAgentSession:
    """Connected session ready to send keyboard/mouse frames (after HELLO or PING)."""

    def __init__(self, target: InputAgentTarget, *, timeout_seconds: float) -> None:
        self._target = target
        self._timeout = timeout_seconds
        self._raw: socket.socket | None = None
        self._sock: socket.socket | ssl.SSLSocket | None = None

    def __enter__(self) -> InputAgentSession:
        addr = (self._target.host, self._target.port)
        raw: socket.socket | None = None
        try:
            raw = socket.create_connection(addr, timeout=self._timeout)
            raw.settimeout(self._timeout)
            self._raw = raw
            self._sock = (
                _wrap_tls(raw, self._target.host) if self._target.use_tls else raw
            )
            _enter_command_session(self._sock, self._target)
            return self
        except Exception:
            if self._sock is not None:
                try:
                    self._sock.close()
                except OSError:
                    pass
            elif raw is not None:
                try:
                    raw.close()
                except OSError:
                    pass
            self._sock = None
            self._raw = None
            raise

    @property
    def _stream(self) -> socket.socket | ssl.SSLSocket:
        if self._sock is None:
            raise RuntimeError("InputAgentSession not entered")
        return self._sock

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _tb: TracebackType | None,
    ) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        self._raw = None

    def send_key_vk_tap(self, vk: int) -> None:
        if not (0 <= vk <= 0xFFFF):
            raise ValueError("vk must fit u16")
        _write_frame(self._stream, _MSG_TEST_VK, struct.pack("<H", vk))

    def send_key_vk_down(self, vk: int) -> None:
        if not (0 <= vk <= 0xFFFF):
            raise ValueError("vk must fit u16")
        _write_frame(self._stream, _MSG_KEY_VK_DOWN, struct.pack("<H", vk))

    def send_key_vk_up(self, vk: int) -> None:
        if not (0 <= vk <= 0xFFFF):
            raise ValueError("vk must fit u16")
        _write_frame(self._stream, _MSG_KEY_VK_UP, struct.pack("<H", vk))

    def send_mouse_move_rel(self, dx: int, dy: int) -> None:
        if not (-32768 <= dx <= 32767 and -32768 <= dy <= 32767):
            raise ValueError("dx/dy must fit i16")
        _write_frame(self._stream, _MSG_MOUSE_MOVE_REL, struct.pack("<hh", dx, dy))

    def send_mouse_button(
        self,
        button: Literal["left", "right", "middle"],
        *,
        up: bool,
    ) -> None:
        bid = {"left": 0, "right": 1, "middle": 2}[button]
        _write_frame(self._stream, _MSG_MOUSE_BUTTON, bytes([bid, 1 if up else 0]))


def _notify_one(target: InputAgentTarget, *, timeout_seconds: float) -> None:
    addr = (target.host, target.port)
    raw = socket.create_connection(addr, timeout=timeout_seconds)
    raw.settimeout(timeout_seconds)
    sock: socket.socket | ssl.SSLSocket = (
        _wrap_tls(raw, target.host) if target.use_tls else raw
    )
    try:
        _handshake_hello_and_ping(sock, target)
    finally:
        sock.close()


def probe_input_agent_target(target: InputAgentTarget, *, timeout_seconds: float) -> None:
    """Connect and run HELLO (when ``token`` is set) + PING; raises on failure."""

    _notify_one(target, timeout_seconds=timeout_seconds)


def run_input_agent_notify_after_monitors(
    topology: Topology,
    computer_id: str,
    *,
    dry_run: bool,
) -> int:
    """Ping configured ``ekvm-input-agent`` for ``computer_id``. Returns 0 on skip/success."""

    cfg = topology.input_agent
    if cfg is None:
        return 0
    target = cfg.targets.get(computer_id)
    if target is None:
        return 0

    tls_note = "tls" if target.use_tls else "tcp"
    auth_note = "token" if target.token else "anonymous"
    dest = f"{target.host}:{target.port}"
    if dry_run:
        print(
            f"Input agent: (would {tls_note} ping {dest}, {auth_note}, "
            f"peerId={target.peer_id!r})"
        )
        return 0

    print(f"Input agent: notifying {dest} ({tls_note}, {auth_note}, peer={target.peer_id!r})")
    try:
        _notify_one(target, timeout_seconds=cfg.timeout_seconds)
    except TimeoutError as exc:
        print(f"Input agent failed (timeout): {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Input agent failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Input agent failed ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1

    return 0
