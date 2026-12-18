import socket
import threading
import time

import cv2
import numpy as np

import common
import sender


class FakeScreen:
    def __init__(self, frames_by_monitor):
        self.frames = frames_by_monitor
        self.monitors = [
            {"left": 0, "top": 0, "width": 3840, "height": 1080},
            {"left": 0, "top": 0, "width": 1920, "height": 1080},
            {"left": 1920, "top": 0, "width": 1920, "height": 1080},
        ]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def grab(self, monitor):
        for idx, mon in enumerate(self.monitors):
            if idx > 0 and mon == monitor:
                return self.frames[idx].copy()
        return self.frames[1].copy()


class DummyHostApp:
    def __init__(self):
        self.control_enabled = True
        self.selected_monitor = 1
        self.logs = []
        self.clipboard_updates = []
        self.sessions = []

    def is_control_enabled(self):
        return self.control_enabled

    def log(self, message):
        self.logs.append(message)

    def set_session(self, session):
        self.sessions.append(session)

    def apply_clipboard(self, text):
        self.clipboard_updates.append(text)


def test_changed_region_identical_and_patch():
    base = np.zeros((100, 200), dtype=np.uint8)
    assert sender.changed_region(base, base.copy()) is None

    tiny = base.copy()
    tiny[10, 10] = 255
    assert sender.changed_region(base, tiny) is None

    modified = base.copy()
    modified[20:40, 50:90] = 200
    bbox = sender.changed_region(base, modified)
    assert bbox is not None
    x, y, w, h = bbox
    assert x <= 50 and y <= 20
    assert x + w >= 90 and y + h >= 40


def test_host_session_loopback_end_to_end(monkeypatch, tmp_path):
    frame1 = np.zeros((1080, 1920, 4), dtype=np.uint8)
    frame1[:, :, 0] = 40
    frame2 = np.zeros((1080, 1920, 4), dtype=np.uint8)
    frame2[:, :, 2] = 200
    frames = {1: frame1, 2: frame2}

    monkeypatch.setattr(sender.mss, "mss", lambda: FakeScreen(frames))

    calls = []
    monkeypatch.setattr(sender.pyautogui, "moveTo", lambda x, y: calls.append(("move", x, y)))
    monkeypatch.setattr(sender.pyautogui, "mouseDown", lambda button: calls.append(("mdown", button)))
    monkeypatch.setattr(sender.pyautogui, "mouseUp", lambda button: calls.append(("mup", button)))
    monkeypatch.setattr(sender.pyautogui, "scroll", lambda amount: calls.append(("scroll", amount)))
    monkeypatch.setattr(sender.pyautogui, "keyDown", lambda name: calls.append(("kdown", name)))
    monkeypatch.setattr(sender.pyautogui, "keyUp", lambda name: calls.append(("kup", name)))

    server_sock, client_sock = socket.socketpair()
    server_sock.settimeout(5)
    client_sock.settimeout(5)

    app = DummyHostApp()
    password = "test-password"
    session_holder = {}

    def run_server():
        fernet = common.server_handshake(server_sock, password)
        assert fernet is not None
        session = sender.HostSession(
            server_sock, fernet, ("127.0.0.1", 12345), password, app
        )
        session.download_dir = str(tmp_path)
        session_holder["session"] = session
        session.start()

    thread = threading.Thread(target=run_server, daemon=True)
    thread.start()

    client_fernet, err = common.client_handshake(client_sock, password)
    assert err is None
    assert client_fernet is not None

    # 1. Monitors message
    header, _ = common.recv_message(client_sock, client_fernet)
    assert header["type"] == "monitors"
    assert len(header["list"]) == 2
    assert header["selected"] == 1

    # 2. Initial full keyframe
    header, payload = common.recv_message(client_sock, client_fernet)
    assert header["type"] == "video"
    assert header["bbox"] == [0, 0, common.FRAME_WIDTH, common.FRAME_HEIGHT]
    decoded = cv2.imdecode(np.frombuffer(payload, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None
    assert decoded.shape == (common.FRAME_HEIGHT, common.FRAME_WIDTH, 3)

    # 3. Switch to monitor 2 and ignore invalid monitor indices
    common.send_message(client_sock, client_fernet, {"type": "monitor", "index": 99})
    common.send_message(client_sock, client_fernet, {"type": "monitor", "index": True})
    common.send_message(client_sock, client_fernet, {"type": "monitor", "index": 2})

    # Wait until video loop switches to monitor 2 and emits full frame
    saw_monitor_2_keyframe = False
    for _ in range(30):
        header, payload = common.recv_message(client_sock, client_fernet)
        assert header is not None
        if header["type"] == "video" and header["bbox"] == [0, 0, common.FRAME_WIDTH, common.FRAME_HEIGHT]:
            img = cv2.imdecode(np.frombuffer(payload, dtype=np.uint8), cv2.IMREAD_COLOR)
            # frame2 is red (BGR channel 2 == 200)
            if img is not None and int(img[:, :, 2].mean()) > 150:
                saw_monitor_2_keyframe = True
                break
    assert saw_monitor_2_keyframe
    assert session_holder["session"].monitor_index == 2

    # 4. Control enabled: mouse & keyboard execute properly (clamped to monitor 2)
    common.send_message(client_sock, client_fernet, {"type": "mouse", "action": "move", "x": 5000, "y": -10})
    common.send_message(client_sock, client_fernet, {"type": "mouse", "action": "left_down"})
    common.send_message(client_sock, client_fernet, {"type": "mouse", "action": "left_up"})
    common.send_message(client_sock, client_fernet, {"type": "mouse", "action": "scroll", "amount": 2})
    common.send_message(client_sock, client_fernet, {"type": "key", "action": "down", "names": ["shift", "a", "not-a-key"]})
    common.send_message(client_sock, client_fernet, {"type": "key", "action": "up", "names": ["a", "shift"]})

    # 5. Clipboard sync
    common.send_message(client_sock, client_fernet, {"type": "clipboard", "text": "hello netdesk"})

    # 6. File upload from client to host (with traversal name sanitized)
    common.send_message(client_sock, client_fernet, {"type": "file_meta", "name": "../../secret.txt", "size": 11})
    common.send_message(client_sock, client_fernet, {"type": "file_chunk"}, b"hello ")
    common.send_message(client_sock, client_fernet, {"type": "file_chunk"}, b"world")
    common.send_message(client_sock, client_fernet, {"type": "file_end", "name": "../../secret.txt"})

    # 7. Host pushes file to client
    outbound = tmp_path / "outbound.bin"
    outbound.write_bytes(b"payload-from-host")
    session_holder["session"].push_file(str(outbound))

    received_file_chunks = []
    got_file_end = False
    for _ in range(50):
        header, payload = common.recv_message(client_sock, client_fernet)
        assert header is not None
        if header["type"] == "file_meta":
            assert header["name"] == "outbound.bin"
        elif header["type"] == "file_chunk":
            received_file_chunks.append(payload)
        elif header["type"] == "file_end":
            got_file_end = True
            break
    assert got_file_end
    assert b"".join(received_file_chunks) == b"payload-from-host"

    # Wait for input_loop to finish writing & closing secret.txt
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if any("Received secret.txt" in msg for msg in app.logs):
            break
        time.sleep(0.01)

    # Verify host received sanitized file and clipboard and input calls
    assert (tmp_path / "secret.txt").read_bytes() == b"hello world"
    assert app.clipboard_updates == ["hello netdesk"]
    assert ("move", 1920 + 1919, 0) in calls
    assert ("mdown", "left") in calls
    assert ("mup", "left") in calls
    assert ("scroll", 2) in calls
    assert ("kdown", "shift") in calls
    assert ("kdown", "a") in calls
    assert ("kup", "a") in calls
    assert ("kup", "shift") in calls
    assert all(c[1] != "not-a-key" for c in calls)

    # 8. Control disabled blocks BOTH mouse and keyboard
    calls.clear()
    app.control_enabled = False
    common.send_message(client_sock, client_fernet, {"type": "mouse", "action": "move", "x": 100, "y": 100})
    common.send_message(client_sock, client_fernet, {"type": "key", "action": "down", "names": ["a"]})
    # Send an invalid token frame to trigger clean session teardown
    bad_token = b"corrupted-fernet-frame"
    client_sock.sendall(common.SIZE_PACK.pack(len(bad_token)) + bad_token)

    thread.join(timeout=3)
    assert not thread.is_alive()
    assert calls == []
    assert session_holder["session"].closed is True
    assert app.sessions[-1] is None
    client_sock.close()
