from __future__ import annotations

import socket
import struct
import threading
import unittest

from ekvm.config import InputAgentTarget
from ekvm.input_agent_client import (
    InputAgentSession,
    probe_input_agent_target,
    run_input_agent_notify_after_monitors,
)


MAGIC = b"EKVM"
WIRE_VERSION = 1
MSG_PING = 1
MSG_PONG = 2
MSG_HELLO = 3
MSG_HELLO_OK = 4
MSG_KEY_VK_DOWN = 11
MSG_MOUSE_MOVE_REL = 20
MSG_MOUSE_BUTTON = 21
MSG_ERROR = 255


def read_exact(sock: socket.socket, n: int) -> bytes:
    out = bytearray()
    while len(out) < n:
        chunk = sock.recv(n - len(out))
        if not chunk:
            raise OSError("connection closed")
        out.extend(chunk)
    return bytes(out)


def read_frame(sock: socket.socket) -> tuple[int, int, bytes]:
    header = read_exact(sock, 12)
    magic, version, msg_type, payload_len = struct.unpack(">4sHHI", header)
    if magic != MAGIC:
        raise AssertionError(f"bad magic {magic!r}")
    payload = read_exact(sock, payload_len) if payload_len else b""
    return version, msg_type, payload


def write_frame(sock: socket.socket, msg_type: int, payload: bytes = b"") -> None:
    sock.sendall(struct.pack(">4sHHI", MAGIC, WIRE_VERSION, msg_type, len(payload)) + payload)


class OneShotAgent:
    def __init__(self, handler) -> None:
        self._handler = handler
        self._listener = socket.create_server(("127.0.0.1", 0))
        self._listener.settimeout(5)
        self.host, self.port = self._listener.getsockname()
        self.error: BaseException | None = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> "OneShotAgent":
        self.thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        try:
            self._listener.close()
        except OSError:
            pass
        self.thread.join(timeout=5)
        if self.thread.is_alive():
            raise AssertionError("test agent did not exit")
        if self.error is not None:
            raise self.error

    def _run(self) -> None:
        try:
            conn, _addr = self._listener.accept()
            with conn:
                conn.settimeout(5)
                self._handler(conn)
        except BaseException as exc:
            self.error = exc
        finally:
            try:
                self._listener.close()
            except OSError:
                pass


def target_for(agent: OneShotAgent, *, token: str | None = "SECRET") -> InputAgentTarget:
    return InputAgentTarget(
        host=agent.host,
        port=agent.port,
        use_tls=False,
        token=token,
        peer_id="pc",
    )


class InputAgentClientTests(unittest.TestCase):
    def test_probe_uses_hello_then_ping_when_token_is_set(self) -> None:
        def handler(conn: socket.socket) -> None:
            version, msg_type, payload = read_frame(conn)
            self.assertEqual(version, WIRE_VERSION)
            self.assertEqual(msg_type, MSG_HELLO)
            self.assertEqual(payload, b"v1\nSECRET\npc\n")
            write_frame(conn, MSG_HELLO_OK, b"v1\npc\n")

            version, msg_type, payload = read_frame(conn)
            self.assertEqual((version, msg_type, payload), (WIRE_VERSION, MSG_PING, b""))
            write_frame(conn, MSG_PONG, b"pong")

        with OneShotAgent(handler) as agent:
            probe_input_agent_target(target_for(agent), timeout_seconds=2)

    def test_session_enters_anonymous_mode_with_ping_then_sends_input_frames(self) -> None:
        seen: list[tuple[int, bytes]] = []

        def handler(conn: socket.socket) -> None:
            _version, msg_type, payload = read_frame(conn)
            self.assertEqual((msg_type, payload), (MSG_PING, b""))
            write_frame(conn, MSG_PONG, b"pong")

            for _ in range(3):
                _version, msg_type, payload = read_frame(conn)
                seen.append((msg_type, payload))

        with OneShotAgent(handler) as agent:
            with InputAgentSession(target_for(agent, token=None), timeout_seconds=2) as sess:
                sess.send_key_vk_down(0x41)
                sess.send_mouse_move_rel(-3, 42)
                sess.send_mouse_button("left", up=True)

        self.assertEqual(
            seen,
            [
                (MSG_KEY_VK_DOWN, struct.pack("<H", 0x41)),
                (MSG_MOUSE_MOVE_REL, struct.pack("<hh", -3, 42)),
                (MSG_MOUSE_BUTTON, bytes([0, 1])),
            ],
        )

    def test_failed_session_handshake_clears_socket_state(self) -> None:
        def handler(conn: socket.socket) -> None:
            _version, msg_type, _payload = read_frame(conn)
            self.assertEqual(msg_type, MSG_PING)
            write_frame(conn, MSG_ERROR, b"not today")

        with OneShotAgent(handler) as agent:
            sess = InputAgentSession(target_for(agent, token=None), timeout_seconds=2)
            with self.assertRaisesRegex(OSError, "server error: not today"):
                sess.__enter__()
            self.assertIsNone(sess._sock)
            self.assertIsNone(sess._raw)

    def test_notify_returns_failure_when_target_rejects_ping(self) -> None:
        class TopologyStub:
            input_agent = type(
                "InputAgentConfigStub",
                (),
                {"timeout_seconds": 2, "targets": {}},
            )()

        def handler(conn: socket.socket) -> None:
            _version, msg_type, _payload = read_frame(conn)
            self.assertEqual(msg_type, MSG_PING)
            write_frame(conn, MSG_ERROR, b"bad ping")

        with OneShotAgent(handler) as agent:
            TopologyStub.input_agent.targets["pc"] = target_for(agent, token=None)
            rc = run_input_agent_notify_after_monitors(
                TopologyStub(),
                "pc",
                dry_run=False,
            )

        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
