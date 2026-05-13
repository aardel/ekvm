from __future__ import annotations

import json
from queue import Queue
from pathlib import Path
import socket
import tempfile
import unittest

from ekvm.cli import main as cli_main
from ekvm.config import ConfigError
from ekvm.director import (
    check_director_ready,
    _close_session,
    _keycode_char_to_vk,
    _queue_event,
    _send_director_event,
)
from tests.test_input_agent_client import (
    MSG_PING,
    MSG_PONG,
    OneShotAgent,
    read_frame,
    write_frame,
)


def write_director_config(path: Path, *, host: str, port: int, local_id: str = "mac") -> None:
    path.write_text(
        json.dumps(
            {
                "computers": [
                    {"id": "mac", "name": "Mac", "os": "macos"},
                    {"id": "pc", "name": "Windows PC", "os": "windows"},
                ],
                "inputDevices": [
                    {"id": "keyboard", "kind": "keyboard", "attachedTo": "mac"}
                ],
                "localComputerId": local_id,
                "monitors": [
                    {
                        "id": "main",
                        "name": "Main display",
                        "backend": "manual",
                        "backendConfig": {},
                        "inputs": {
                            "mac": {"label": "Mac input"},
                            "pc": {"label": "PC input"},
                        },
                    }
                ],
                "inputAgent": {
                    "timeoutSeconds": 2,
                    "targets": {
                        "pc": {
                            "host": host,
                            "port": port,
                            "tls": False,
                            "token": None,
                        }
                    },
                },
            }
        ),
        encoding="utf-8",
    )


class DirectorQueueTests(unittest.TestCase):
    def test_queue_event_counts_backpressure_drops(self) -> None:
        q: Queue[object] = Queue(maxsize=1)
        dropped = [0]

        self.assertTrue(_queue_event(q, ("down", 0x41), dropped))
        self.assertFalse(_queue_event(q, ("up", 0x41), dropped))

        self.assertEqual(dropped, [1])
        self.assertEqual(q.get_nowait(), ("down", 0x41))


class FakeSession:
    def __init__(self) -> None:
        self.sent: list[tuple[object, ...]] = []
        self.closed = False

    def send_mouse_move_rel(self, dx: int, dy: int) -> None:
        self.sent.append(("move", dx, dy))

    def send_mouse_button(self, button: str, *, up: bool) -> None:
        self.sent.append(("btn", button, up))

    def send_key_vk_down(self, vk: int) -> None:
        self.sent.append(("down", vk))

    def send_key_vk_up(self, vk: int) -> None:
        self.sent.append(("up", vk))

    def __exit__(self, *_exc) -> None:
        self.closed = True


class DirectorSessionHelperTests(unittest.TestCase):
    def test_send_director_event_dispatches_all_wire_events(self) -> None:
        sess = FakeSession()

        _send_director_event(sess, ("move", -2, 4))
        _send_director_event(sess, ("btn", "left", True))
        _send_director_event(sess, ("down", 0x41))
        _send_director_event(sess, ("up", 0x41))

        self.assertEqual(
            sess.sent,
            [
                ("move", -2, 4),
                ("btn", "left", True),
                ("down", 0x41),
                ("up", 0x41),
            ],
        )

    def test_send_director_event_rejects_unknown_kind(self) -> None:
        with self.assertRaisesRegex(ValueError, "unknown director event kind"):
            _send_director_event(FakeSession(), ("wheel", 1))

    def test_close_session_is_idempotent_for_none(self) -> None:
        _close_session(None)
        sess = FakeSession()
        _close_session(sess)
        self.assertTrue(sess.closed)


class DirectorKeyMappingTests(unittest.TestCase):
    def test_keycode_char_maps_letters_digits_and_unshifted_punctuation(self) -> None:
        cases = {
            "a": 0x41,
            "Z": 0x5A,
            "7": 0x37,
            "`": 0xC0,
            "-": 0xBD,
            "=": 0xBB,
            "[": 0xDB,
            "]": 0xDD,
            "\\": 0xDC,
            ";": 0xBA,
            "'": 0xDE,
            ",": 0xBC,
            ".": 0xBE,
            "/": 0xBF,
        }
        for char, vk in cases.items():
            with self.subTest(char=char):
                self.assertEqual(_keycode_char_to_vk(type("K", (), {"char": char})()), vk)

    def test_keycode_char_maps_shifted_us_punctuation_to_base_vk(self) -> None:
        cases = {
            "~": 0xC0,
            "_": 0xBD,
            "+": 0xBB,
            "{": 0xDB,
            "}": 0xDD,
            "|": 0xDC,
            ":": 0xBA,
            '"': 0xDE,
            "<": 0xBC,
            ">": 0xBE,
            "?": 0xBF,
            "!": 0x31,
            "@": 0x32,
            "#": 0x33,
            "$": 0x34,
            "%": 0x35,
            "^": 0x36,
            "&": 0x37,
            "*": 0x38,
            "(": 0x39,
            ")": 0x30,
        }
        for char, vk in cases.items():
            with self.subTest(char=char):
                self.assertEqual(_keycode_char_to_vk(type("K", (), {"char": char})()), vk)


class DirectorCheckTests(unittest.TestCase):
    def test_check_director_ready_uses_input_agent_handshake(self) -> None:
        def handler(conn: socket.socket) -> None:
            _version, msg_type, payload = read_frame(conn)
            self.assertEqual((msg_type, payload), (MSG_PING, b""))
            write_frame(conn, MSG_PONG, b"pong")

        with tempfile.TemporaryDirectory() as td, OneShotAgent(handler) as agent:
            config_path = Path(td) / "topology.json"
            write_director_config(config_path, host=agent.host, port=agent.port)
            self.assertEqual(
                check_director_ready(config_path, target_computer_id="pc"),
                0,
            )

    def test_check_director_ready_rejects_running_on_target_peer(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "topology.json"
            write_director_config(config_path, host="127.0.0.1", port=19735, local_id="pc")

            with self.assertRaisesRegex(ConfigError, "localComputerId matches --to target"):
                check_director_ready(config_path, target_computer_id="pc")

    def test_cli_director_check_returns_success_without_pynput(self) -> None:
        def handler(conn: socket.socket) -> None:
            _version, msg_type, payload = read_frame(conn)
            self.assertEqual((msg_type, payload), (MSG_PING, b""))
            write_frame(conn, MSG_PONG, b"pong")

        with tempfile.TemporaryDirectory() as td, OneShotAgent(handler) as agent:
            config_path = Path(td) / "topology.json"
            write_director_config(config_path, host=agent.host, port=agent.port)
            rc = cli_main(
                [
                    "--config",
                    str(config_path),
                    "director",
                    "--to",
                    "pc",
                    "--check",
                ]
            )

        self.assertEqual(rc, 0)

if __name__ == "__main__":
    unittest.main()
