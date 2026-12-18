import socket

import audio


def test_audio_unavailable_returns_false(monkeypatch):
    monkeypatch.setattr(audio, "HAVE_AUDIO", False)
    link = audio.AudioLink("secret", "127.0.0.1", 5002)
    assert link.start() is False
    link.stop()


def test_audio_bind_failure_cleans_up_sockets(monkeypatch):
    monkeypatch.setattr(audio, "HAVE_AUDIO", True)

    busy = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    busy.bind(("0.0.0.0", 0))
    busy_port = busy.getsockname()[1]

    try:
        link = audio.AudioLink("secret", "127.0.0.1", 5002, port_in=busy_port)
        assert link.start() is False
        assert link.sender_sock is None
        assert link.receiver_sock is None
        link.stop()
    finally:
        busy.close()
