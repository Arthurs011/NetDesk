import socket
import threading

import pytest

import common


def socket_pair():
    s1, s2 = socket.socketpair()
    s1.settimeout(2)
    s2.settimeout(2)
    return s1, s2


def test_auth_round_trip_success():
    server, client = socket_pair()
    password = "secret-pass"
    result = {}

    def srv():
        conn = server
        f = common.server_handshake(conn, password)
        result["fernet"] = f

    t = threading.Thread(target=srv)
    t.start()
    fernet, err = common.client_handshake(client, password)
    t.join(timeout=2)
    assert err is None
    assert fernet is not None
    assert result["fernet"] is not None
    # both sides can exchange messages
    common.send_message(client, fernet, {"type": "ping", "n": 1}, b"abc")
    header, payload = common.recv_message(server, result["fernet"])
    assert header == {"type": "ping", "n": 1}
    assert payload == b"abc"
    server.close()
    client.close()


def test_auth_wrong_password_fails():
    server, client = socket_pair()

    def srv():
        common.server_handshake(server, "correct")

    t = threading.Thread(target=srv)
    t.start()
    fernet, err = common.client_handshake(client, "wrong")
    t.join(timeout=2)
    assert fernet is None
    assert err
    server.close()
    client.close()


def test_auth_bad_magic_fails():
    server, client = socket_pair()
    out = {}

    def srv():
        out["result"] = common.server_handshake(server, "pw")

    t = threading.Thread(target=srv)
    t.start()
    client.sendall(b"BADMAGIC!")
    t.join(timeout=2)
    assert out.get("result") is None
    server.close()
    client.close()


def test_recv_exact_returns_none_on_eof():
    server, client = socket_pair()
    client.close()
    assert common.recv_exact(server, 10) is None
    server.close()


def test_send_recv_message_round_trip():
    server, client = socket_pair()
    f = common.make_fernet("pw", b"0123456789abcdef")
    common.send_message(client, f, {"type": "file_chunk", "name": "x"}, b"hello")
    header, payload = common.recv_message(server, f)
    assert header["type"] == "file_chunk"
    assert header["name"] == "x"
    assert payload == b"hello"
    server.close()
    client.close()


def test_recv_message_rejects_oversized_frame():
    server, client = socket_pair()
    # send a declared size larger than max
    client.sendall(common.SIZE_PACK.pack(common.MAX_MESSAGE_BYTES + 1))
    header, payload = common.recv_message(server, common.make_fernet("pw", b"0123456789abcdef"))
    assert header is None
    server.close()
    client.close()


def test_recv_message_rejects_zero_size():
    server, client = socket_pair()
    client.sendall(common.SIZE_PACK.pack(0))
    header, payload = common.recv_message(server, common.make_fernet("pw", b"0123456789abcdef"))
    assert header is None
    server.close()
    client.close()


def test_resolve_key_event_letters_and_symbols():
    assert common.resolve_key_event("a", "a") == ["a"]
    assert common.resolve_key_event("A", "A") == ["shift", "a"]
    assert common.resolve_key_event("!", "exclam") == ["shift", "1"]
    assert common.resolve_key_event("", "Return") == ["enter"]
    assert common.resolve_key_event("", "F5") == ["f5"]
    assert common.resolve_key_event("", "unknownkey") == []


def test_sanitize_filename():
    assert common.sanitize_filename("../evil.txt") == "evil.txt"
    assert common.sanitize_filename("..\\evil.txt") == "evil.txt"
    assert common.sanitize_filename("") == "file.bin"
    assert common.sanitize_filename("/tmp/a/b/c.bin") == "c.bin"


def test_send_message_rejects_too_large_payload():
    server, client = socket_pair()
    f = common.make_fernet("pw", b"0123456789abcdef")
    with pytest.raises(ValueError):
        common.send_message(client, f, {"type": "x"}, b"x" * (common.MAX_MESSAGE_BYTES + 1))
    server.close()
    client.close()


def test_recv_message_corrupted_token_returns_none():
    server, client = socket_pair()
    f = common.make_fernet("pw", b"0123456789abcdef")
    garbage = b"not-a-valid-fernet-token"
    client.sendall(common.SIZE_PACK.pack(len(garbage)) + garbage)
    assert common.recv_message(server, f) == (None, None)
    server.close()
    client.close()


def test_recv_message_invalid_json_and_non_dict():
    server, client = socket_pair()
    f = common.make_fernet("pw", b"0123456789abcdef")

    for bad_body in (b"no-newline-here", b"{not-json\n", b"[1, 2, 3]\n"):
        encrypted = f.encrypt(bad_body)
        client.sendall(common.SIZE_PACK.pack(len(encrypted)) + encrypted)
        assert common.recv_message(server, f) == (None, None)

    server.close()
    client.close()


def test_handshake_handles_closed_socket():
    server, client = socket_pair()
    client.close()
    assert common.server_handshake(server, "pw") is None
    server.close()

    server2, client2 = socket_pair()
    server2.close()
    fernet, err = common.client_handshake(client2, "pw")
    assert fernet is None
    assert err
    client2.close()


def test_resolve_key_event_control_chords_and_function_keys():
    assert common.resolve_key_event("\x01", "a") == ["a"]
    assert common.resolve_key_event("", "F12") == ["f12"]
    assert common.resolve_key_event("", "F24") == ["f24"]
    assert common.resolve_key_event("", "F25") == []


def test_sanitize_filename_dots_and_whitespace():
    assert common.sanitize_filename(".") == "file.bin"
    assert common.sanitize_filename("..") == "file.bin"
    assert common.sanitize_filename("   ") == "file.bin"
    assert common.sanitize_filename("dir/sub/photo.png") == "photo.png"
    assert common.sanitize_filename("C:\\temp\\doc.pdf") == "doc.pdf"
