"""Cross-platform input director: capture local KB/mouse, send to ``ekvm-input-agent``.

Runs on **any OS** where `pynput` works (Windows, macOS, X11 Linux). The peer
must run ``ekvm-input-agent serve`` and accept the wire protocol (today: Windows
inject expects **Windows virtual-key** codes in keyboard messages; mouse deltas
are relative pixels).

Install: ``pip install -e ".[director]"``.

macOS: grant **Accessibility** / **Input Monitoring** for the terminal/Python when
prompted. Linux Wayland often blocks global capture - use X11 session for this MVP.
"""

from __future__ import annotations

import sys
import threading
import time
from queue import Empty, Full, Queue
from typing import Any

from ekvm.config import ConfigError, InputAgentTarget, Topology, load_topology
from ekvm.input_agent_client import InputAgentSession


def _queue_event(q: Queue[Any], event: Any, dropped_events: list[int]) -> bool:
    """Queue one input event, recording drops instead of hiding backpressure."""

    try:
        q.put_nowait(event)
    except Full:
        dropped_events[0] += 1
        return False
    return True


def _require_pynput() -> tuple[Any, Any, Any]:
    try:
        from pynput import keyboard, mouse
        from pynput.keyboard import Key, KeyCode
    except ImportError as exc:
        raise ConfigError(
            "The director needs pynput. Install with:\n"
            '  pip install -e ".[director]"'
        ) from exc
    return keyboard, mouse, (Key, KeyCode)


def _stop_key_from_name(name: str, Key: Any) -> Any:
    n = name.strip().lower()
    table: dict[str, Any] = {
        "f12": Key.f12,
        "f11": Key.f11,
        "f10": Key.f10,
        "escape": Key.esc,
        "esc": Key.esc,
    }
    if n in table:
        return table[n]
    if n.startswith("f") and n[1:].isdigit():
        i = int(n[1:])
        if 1 <= i <= 24:
            return getattr(Key, f"f{i}")
    raise ConfigError(f"Unknown --stop-key {name!r} (try f12, escape, f1...f24)")


def _build_key_vk_map(Key: Any) -> dict[Any, int]:
    m: dict[Any, int] = {
        Key.space: 0x20,
        Key.enter: 0x0D,
        Key.tab: 0x09,
        Key.backspace: 0x08,
        Key.delete: 0x2E,
        Key.esc: 0x1B,
        Key.shift: 0x10,
        Key.left: 0x25,
        Key.up: 0x26,
        Key.right: 0x27,
        Key.down: 0x28,
        Key.home: 0x24,
        Key.end: 0x23,
        Key.page_up: 0x21,
        Key.page_down: 0x22,
        Key.insert: 0x2D,
    }
    for attr, vk in (
        ("shift_l", 0xA0),
        ("shift_r", 0xA1),
        ("ctrl", 0x11),
        ("ctrl_l", 0xA2),
        ("ctrl_r", 0xA3),
        ("alt", 0x12),
        ("alt_l", 0xA4),
        ("alt_r", 0xA5),
        ("cmd", 0x5B),
        ("cmd_l", 0x5B),
        ("cmd_r", 0x5C),
        ("menu", 0x5D),
    ):
        k = getattr(Key, attr, None)
        if k is not None:
            m[k] = vk
    for i in range(1, 25):
        k = getattr(Key, f"f{i}", None)
        if k is not None:
            m[k] = 0x70 + (i - 1)
    return m


def _keycode_char_to_vk(key: Any) -> int | None:
    c = getattr(key, "char", None)
    if not c or len(c) != 1:
        return None
    o = ord(c)
    if ord("a") <= o <= ord("z"):
        return 0x41 + (o - ord("a"))
    if ord("A") <= o <= ord("Z"):
        return 0x41 + (o - ord("A"))
    if ord("0") <= o <= ord("9"):
        return 0x30 + (o - ord("0"))
    punctuation_vk = {
        "`": 0xC0,
        "~": 0xC0,
        "-": 0xBD,
        "_": 0xBD,
        "=": 0xBB,
        "+": 0xBB,
        "[": 0xDB,
        "{": 0xDB,
        "]": 0xDD,
        "}": 0xDD,
        "\\": 0xDC,
        "|": 0xDC,
        ";": 0xBA,
        ":": 0xBA,
        "'": 0xDE,
        '"': 0xDE,
        ",": 0xBC,
        "<": 0xBC,
        ".": 0xBE,
        ">": 0xBE,
        "/": 0xBF,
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
    return punctuation_vk.get(c)


def _pynput_key_to_wire_vk(key: Any, Key: Any, KeyCode: Any, vk_map: dict[Any, int]) -> int | None:
    if isinstance(key, KeyCode):
        vk_attr = getattr(key, "vk", None)
        if vk_attr is not None:
            return int(vk_attr) & 0xFFFF
        return _keycode_char_to_vk(key)
    return vk_map.get(key)


def _pynput_button_name(button: Any, Button: Any) -> str | None:
    if button == Button.left:
        return "left"
    if button == Button.right:
        return "right"
    if button == Button.middle:
        return "middle"
    return None


def _send_director_event(sess: InputAgentSession, item: Any) -> None:
    kind = item[0]
    if kind == "move":
        _, dx, dy = item
        sess.send_mouse_move_rel(dx, dy)
    elif kind == "btn":
        _, name, up = item
        sess.send_mouse_button(name, up=up)  # type: ignore[arg-type]
    elif kind == "down":
        _, vk = item
        sess.send_key_vk_down(vk)
    elif kind == "up":
        _, vk = item
        sess.send_key_vk_up(vk)
    else:
        raise ValueError(f"unknown director event kind {kind!r}")


def _close_session(sess: InputAgentSession | None) -> None:
    if sess is None:
        return
    sess.__exit__(None, None, None)


def _open_session(target: InputAgentTarget, timeout: float) -> InputAgentSession:
    sess = InputAgentSession(target, timeout_seconds=timeout)
    sess.__enter__()
    return sess


def _director_target(
    topology: Topology,
    target_computer_id: str,
) -> tuple[InputAgentTarget, float]:
    if topology.input_agent is None:
        raise ConfigError("Topology has no inputAgent block (director needs targets.<id>).")
    target = topology.input_agent.targets.get(target_computer_id)
    if target is None:
        raise ConfigError(
            f"No inputAgent.targets[{target_computer_id!r}] - add an entry for the peer."
        )

    if topology.local_computer_id == target_computer_id:
        raise ConfigError(
            "localComputerId matches --to target; the director must run on the "
            "machine that has the physical keyboard/mouse, not on the inject peer."
        )

    return target, float(topology.input_agent.timeout_seconds)


def check_director_ready(config_path: Any, *, target_computer_id: str) -> int:
    """Verify topology target and input-agent handshake without capturing input."""

    topology = load_topology(config_path)
    target, timeout = _director_target(topology, target_computer_id)
    comp = topology.computer(target_computer_id)

    print(
        f"Director check -> {comp.name} ({target_computer_id}) at "
        f"{target.host}:{target.port} (tls={target.use_tls}, peer={target.peer_id!r})"
    )
    try:
        with InputAgentSession(target, timeout_seconds=timeout):
            pass
    except TimeoutError as exc:
        print(f"Input agent check failed (timeout): {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Input agent check failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Input agent check failed ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1

    print("Input agent check OK: handshake accepted; director can start.")
    return 0


def run_director(
    config_path: Any,
    *,
    target_computer_id: str,
    grab: bool = False,
    stop_key_name: str = "f12",
    reconnect_attempts: int = 3,
    reconnect_delay_seconds: float = 1.0,
) -> int:
    """Block until stop key or error. Returns 0 on clean stop, 1 on failure."""

    if reconnect_attempts < 0:
        raise ConfigError("--reconnect-attempts must be zero or greater")
    if reconnect_delay_seconds < 0:
        raise ConfigError("--reconnect-delay must be zero or greater")

    topology = load_topology(config_path)
    target, timeout = _director_target(topology, target_computer_id)
    comp = topology.computer(target_computer_id)

    keyboard, mouse, (Key, KeyCode) = _require_pynput()
    Button = mouse.Button
    vk_map = _build_key_vk_map(Key)
    stop_key = _stop_key_from_name(stop_key_name, Key)

    print(
        f"Director -> {comp.name} ({target_computer_id}) at "
        f"{target.host}:{target.port} (tls={target.use_tls}, peer={target.peer_id!r})",
        file=sys.stderr,
    )
    print(
        f"Stop: press {stop_key_name!r} to exit. "
        f"Grab local input: {grab}. "
        f"Reconnect attempts: {reconnect_attempts}, delay: {reconnect_delay_seconds:g}s. "
        "Peer agent must implement the wire (Windows VK for keys today).",
        file=sys.stderr,
    )

    q: Queue[Any] = Queue(maxsize=4096)
    stop = threading.Event()
    failed = threading.Event()
    dropped_events = [0]
    session_box: list[InputAgentSession | None] = [None]

    def reconnect_after_send_failure(exc: BaseException) -> bool:
        print(f"Director send failed: {exc}", file=sys.stderr)
        if reconnect_attempts == 0:
            return False

        _close_session(session_box[0])
        session_box[0] = None

        for attempt in range(1, reconnect_attempts + 1):
            if stop.is_set():
                return False
            if reconnect_delay_seconds:
                time.sleep(reconnect_delay_seconds)
            print(
                f"Director reconnect attempt {attempt}/{reconnect_attempts} ...",
                file=sys.stderr,
            )
            try:
                session_box[0] = _open_session(target, timeout)
            except (TimeoutError, OSError) as retry_exc:
                print(f"Director reconnect failed: {retry_exc}", file=sys.stderr)
                continue
            except Exception as retry_exc:
                print(
                    f"Director reconnect failed ({type(retry_exc).__name__}): {retry_exc}",
                    file=sys.stderr,
                )
                continue

            print("Director reconnected.", file=sys.stderr)
            return True

        return False

    def sender() -> None:
        while not stop.is_set():
            try:
                item = q.get(timeout=0.05)
            except Empty:
                continue
            if item is None:
                break
            while not stop.is_set():
                sess = session_box[0]
                if sess is None:
                    if not reconnect_after_send_failure(OSError("not connected")):
                        failed.set()
                        stop.set()
                        break
                    continue
                try:
                    _send_director_event(sess, item)
                    break
                except (BrokenPipeError, ConnectionResetError, OSError) as exc:
                    if not reconnect_after_send_failure(exc):
                        failed.set()
                        stop.set()
                        break

    last_xy: list[float | None] = [None, None]

    def on_move(x: float, y: float) -> None:
        lx, ly = last_xy[0], last_xy[1]
        if lx is not None and ly is not None:
            dx = int(round(x - lx))
            dy = int(round(y - ly))
            if dx != 0 or dy != 0:
                dx = max(-32768, min(32767, dx))
                dy = max(-32768, min(32767, dy))
                _queue_event(q, ("move", dx, dy), dropped_events)
        last_xy[0] = x
        last_xy[1] = y

    def on_click(_x: float, _y: float, button: Any, pressed: bool) -> None:
        name = _pynput_button_name(button, Button)
        if name is None:
            return
        _queue_event(q, ("btn", name, not pressed), dropped_events)

    def on_press(key: Any) -> bool | None:
        if key == stop_key:
            print("Stop key pressed; exiting.", file=sys.stderr)
            stop.set()
            return False
        vk = _pynput_key_to_wire_vk(key, Key, KeyCode, vk_map)
        if vk is not None:
            _queue_event(q, ("down", vk), dropped_events)
        return None

    def on_release(key: Any) -> None:
        if key == stop_key:
            return
        vk = _pynput_key_to_wire_vk(key, Key, KeyCode, vk_map)
        if vk is not None:
            _queue_event(q, ("up", vk), dropped_events)

    try:
        try:
            session_box[0] = _open_session(target, timeout)
        except TimeoutError as exc:
            print(f"Director initial connection failed (timeout): {exc}", file=sys.stderr)
            return 1
        except OSError as exc:
            print(f"Director initial connection failed: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            print(
                f"Director initial connection failed ({type(exc).__name__}): {exc}",
                file=sys.stderr,
            )
            return 1

        try:
            t = threading.Thread(target=sender, daemon=True)
            t.start()
            ml = mouse.Listener(on_move=on_move, on_click=on_click, suppress=grab)
            kl = keyboard.Listener(
                on_press=on_press, on_release=on_release, suppress=grab
            )
            ml.start()
            kl.start()
            try:
                while not stop.is_set():
                    stop.wait(0.2)
            finally:
                ml.stop()
                kl.stop()
                try:
                    q.put_nowait(None)
                except Full:
                    pass
                t.join(timeout=2.0)
        finally:
            _close_session(session_box[0])
            session_box[0] = None
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    if dropped_events[0]:
        print(
            f"Director dropped {dropped_events[0]} input event(s) because the "
            "send queue filled. This usually means the peer or network could "
            "not keep up.",
            file=sys.stderr,
        )
    if failed.is_set():
        return 1
    return 0
