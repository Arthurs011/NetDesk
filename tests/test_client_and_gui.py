import socket
import time
import tkinter as tk
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

import common
import reciever
import sender


@pytest.fixture(scope="module")
def tk_root():
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Tkinter display unavailable: {exc}")
    root.withdraw()
    yield root
    try:
        root.destroy()
    except tk.TclError:
        pass


def pump_tk(root, condition, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root.update()
        if condition():
            return True
        time.sleep(0.02)
    return condition()


def _loopback_connect_allowed():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    try:
        cli = socket.create_connection(("127.0.0.1", port), timeout=1)
        cli.close()
        conn, _ = srv.accept()
        conn.close()
        return True
    except PermissionError:
        return False
    finally:
        srv.close()


def test_client_video_input_and_file_lifecycle(tk_root, tmp_path):
    win = tk.Toplevel(tk_root)
    win.withdraw()
    try:
        app = reciever.ClientApp(win)
        app.download_dir = str(tmp_path)
        sent = []
        app.send_input = lambda msg_type, payload: sent.append((msg_type, payload))

        # Entry keystrokes and disconnected keys are ignored
        entry = tk.Entry(win)
        app.on_key_press(SimpleNamespace(char="a", keysym="a", keycode=65, widget=app.canvas))
        assert app.pressed_keys == {}

        app.connected = True
        app.on_key_press(SimpleNamespace(char="a", keysym="a", keycode=65, widget=entry))
        assert sent == []

        # Key press, repeat suppression, and release
        app.on_key_press(SimpleNamespace(char="A", keysym="A", keycode=65, widget=app.canvas))
        app.on_key_press(SimpleNamespace(char="A", keysym="A", keycode=65, widget=app.canvas))
        assert len(sent) == 1
        assert sent[0] == ("key", {"action": "down", "names": ["shift", "a"]})

        app.on_key_release(SimpleNamespace(char="A", keysym="A", keycode=65, widget=app.canvas))
        assert sent[1] == ("key", {"action": "up", "names": ["a", "shift"]})

        # Zero scroll delta ignored; non-zero forwarded
        app.on_mouse_wheel(SimpleNamespace(delta=0))
        app.on_mouse_wheel(SimpleNamespace(delta=120))
        assert sent[-1] == ("mouse", {"action": "scroll", "amount": 1})

        # Video decoding including out-of-bounds bbox resilience
        patch = np.full((60, 80, 3), 123, dtype=np.uint8)
        ok, enc = cv2.imencode(".jpg", patch)
        assert ok
        app.handle_video({"bbox": [10, 20, 80, 60], "fps": 30.0}, enc.tobytes())
        assert app.latest_image is not None

        # Out-of-bounds bbox is safely ignored without raising ValueError
        app.handle_video({"bbox": [-5, 0, 20, 20], "fps": 30.0}, enc.tobytes())
        app.handle_video({"bbox": [common.FRAME_WIDTH + 10, 0, 20, 20], "fps": 30.0}, enc.tobytes())

        # File reception and traversal sanitization
        app._start_receive_file({"name": "../payload.txt", "size": 5})
        app._append_file(b"12345")
        app._finish_receive_file("../payload.txt")
        assert (tmp_path / "payload.txt").read_bytes() == b"12345"

        # Disconnect releases held keys and closes open file handle
        app.on_key_press(SimpleNamespace(char="b", keysym="b", keycode=66, widget=app.canvas))
        app._start_receive_file({"name": "partial.bin", "size": 10})
        app.disconnect()
        assert app.connected is False
        assert app.file_handle is None
        assert app.pressed_keys == {}
        assert app.latest_image is None
    finally:
        win.destroy()


def test_gui_host_and_client_loopback(tk_root, monkeypatch):
    class FakeScreen:
        monitors = [
            {"left": 0, "top": 0, "width": 1280, "height": 720},
            {"left": 0, "top": 0, "width": 1280, "height": 720},
        ]

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def grab(self, _monitor):
            img = np.zeros((720, 1280, 4), dtype=np.uint8)
            img[:, :, 1] = 180
            return img

    monkeypatch.setattr(sender.mss, "mss", lambda: FakeScreen())

    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()

    if not _loopback_connect_allowed():
        pending_pairs = []

        class PairServerSocket:
            def __init__(self):
                self.closed = False

            def setsockopt(self, *_args):
                pass

            def bind(self, _addr):
                pass

            def listen(self, _backlog):
                pass

            def accept(self):
                while not self.closed and not pending_pairs:
                    time.sleep(0.01)
                if self.closed:
                    raise OSError("closed")
                return pending_pairs.pop(0)

            def close(self):
                self.closed = True

        real_socket = socket.socket

        def fake_socket(family=socket.AF_INET, type_=socket.SOCK_STREAM, *args, **kwargs):
            if family == socket.AF_INET and type_ == socket.SOCK_STREAM:
                return PairServerSocket()
            return real_socket(family, type_, *args, **kwargs)

        monkeypatch.setattr(sender.socket, "socket", fake_socket)

        def fake_create_connection(addr, timeout=None):
            s_srv, s_cli = socket.socketpair()
            pending_pairs.append((s_srv, (addr[0], addr[1])))
            return s_cli

        monkeypatch.setattr(reciever.socket, "create_connection", fake_create_connection)

    host_win = tk.Toplevel(tk_root)
    host_win.withdraw()
    client_win = tk.Toplevel(tk_root)
    client_win.withdraw()

    try:
        host_app = sender.HostApp(host_win)
        # Toggling audio sync when disconnected should be a safe no-op
        host_app._sync_audio()

        host_app.port_var.set(str(port))
        host_app.password_var.set("loopback-pw")
        host_app.start_listener()
        assert host_app.running is True

        client_app = reciever.ClientApp(client_win)
        client_app.ip_var.set("127.0.0.1")
        client_app.port_var.set(str(port))

        # Wrong password resets Connect button back to normal
        client_app.password_var.set("wrong-pw")
        client_app.connect()
        assert pump_tk(
            tk_root,
            lambda: str(client_app.connect_btn["state"]) == "normal"
            and "Failed:" in client_app.status_label.cget("text"),
            timeout=5.0,
        )

        # Correct password connects and streams at least one frame
        client_app.password_var.set("loopback-pw")
        client_app.connect()
        assert pump_tk(
            tk_root,
            lambda: client_app.connected and client_app.latest_image is not None,
            timeout=5.0,
        )

        client_app.disconnect()
        assert pump_tk(tk_root, lambda: host_app.session is None, timeout=3.0)
        host_app.stop_listener()
        assert host_app.running is False
    finally:
        client_win.destroy()
        host_win.destroy()
