# NetDesk

LAN remote desktop control written in Python — live delta-encoded screen streaming, mouse & keyboard control, multi-monitor switching, bidirectional file transfer, clipboard sync, and optional UDP voice relay over an encrypted, password-authenticated connection.

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](./pyproject.toml)
[![Tests](https://img.shields.io/badge/tests-21%20passed-2ea043)](./tests)
[![Ruff](https://img.shields.io/badge/lint-ruff%20clean-2ea043)](./pyproject.toml)
[![License: PoC](https://img.shields.io/badge/status-LAN%20PoC-58a6ff)](#status)

<p align="center">
  <img src="./docs/media/netdesk-demo.webp" alt="NetDesk Controller streaming live over encrypted 127.0.0.1 TCP (24 fps)" width="100%" />
  <br />
  <sub>Actual <code>reciever.py</code> Tkinter window connected to <code>sender.py</code> over <code>127.0.0.1</code> with a sample desktop feed (live typing, cursor motion, and Monitor 1 &rarr; 2 switch at 24 fps).</sub>
</p>

## Screenshots

| Host Console (`sender.py`) | Controller (`reciever.py`) |
| :---: | :---: |
| <img src="./docs/media/host-console.png" alt="NetDesk Host Console screenshot" width="100%" /> | <img src="./docs/media/controller-gui.png" alt="NetDesk Controller GUI screenshot" width="100%" /> |
| Listening, password auth, monitor picker, control toggle, live log | Live `1280×720` viewport, monitor switch, file transfer status bar & FPS |

## How Delta Streaming Works

`sender.py` captures the selected monitor with `mss`, resizes to `1280×720`, runs `changed_region()` (`cv2.absdiff`), and only JPEG-encodes the changed bounding box (`q=60`). When the screen is idle, a zero-byte heartbeat (`bbox=None`) is sent instead of a full frame. Switching monitors resets `prev_gray` so a full keyframe is emitted immediately.

<p align="center">
  <img src="./docs/media/delta-encoding.webp" alt="Real output of sender.changed_region() showing dirty rectangle and JPEG byte savings (24 fps)" width="100%" />
  <br />
  <sub>Actual <code>sender.changed_region()</code> output and real JPEG (<code>q=60</code>) payload sizes — typically ~2–5 KB per delta update vs ~43 KB full frame.</sub>
</p>

## Features

- **Delta screen streaming** — `cv2.absdiff` dirty-rectangle cropping (`min_ratio=0.0001`), JPEG `q=60`, idle heartbeats
- **Remote input** — clamped `pyautogui` mouse (`move` / click / scroll, `30ms` move throttle) and shift-aware keyboard chords (`resolve_key_event`), gated by `allow_control`
- **Multi-monitor** — live display switching from the controller toolbar
- **Encrypted auth & framing** — `NETDESK\x01` challenge-response (`HMAC-SHA256` over `PBKDF2` `200,000` iters) + `Fernet` (`AES-128-CBC` + `HMAC-SHA256`), capped at `16 MiB`
- **File transfer** — bidirectional `64 KB` chunks over TCP `:5001` into `downloads/`, with `sanitize_filename()` traversal protection
- **Clipboard sync** — bidirectional (`400ms` poll) with echo guard (`last_clipboard`)
- **Voice relay (optional)** — full-duplex `16 kHz` mono `int16` audio encrypted with `Fernet` over UDP `:5002` (requires `pyaudio`)

## Architecture

```mermaid
flowchart LR
    subgraph Host["Host (sender.py)"]
        HUI["HostApp (Tkinter)"]
        CAP["mss capture (per-thread)"]
        DEL["cv2.absdiff -> JPEG q60"]
        INP["pyautogui (clamped)"]
    end

    subgraph Proto["common.py"]
        AUTH["HMAC-SHA256 Handshake\nPBKDF2 (200k) + Fernet"]
        FRAME["4B Length + Encrypted\nJSON Header \\n Payload"]
    end

    subgraph Ctrl["Controller (reciever.py)"]
        CUI["ClientApp (Tkinter Canvas)"]
        DEC["cv2.imdecode compositor"]
        EVT["Mouse/Key capture\n+ Monitor picker"]
    end

    CAP --> DEL --> FRAME
    FRAME <-->|"TCP :5001"| CUI
    CUI --> DEC
    EVT --> FRAME --> INP
    HUI <--> AUTH <--> CUI
    Host <-.->|"UDP :5002 (audio.py)"| Ctrl
```

```mermaid
sequenceDiagram
    participant C as Controller (reciever.py)
    participant H as Host (sender.py)
    C->>H: NETDESK\x01 (magic header)
    H->>C: 16B salt + 16B challenge (os.urandom)
    Note over C: key = PBKDF2-HMAC-SHA256(password, salt, 200k)
    C->>H: HMAC-SHA256(key, challenge)
    Note over H: hmac.compare_digest()
    H->>C: \x01 (OK)
    C<<->>H: Fernet-encrypted framed messages (max 16 MiB)
```

| Module | Role |
| :--- | :--- |
| [`sender.py`](./sender.py) | Host console, listener, per-thread `mss` capture, delta encoder, input executor, file sender |
| [`reciever.py`](./reciever.py) | Controller GUI, live canvas compositor, input capture, monitor picker, file receiver |
| [`common.py`](./common.py) | Shared protocol: auth handshake, `Fernet` framing, key mapping, filename sanitization |
| [`audio.py`](./audio.py) | Optional encrypted UDP voice relay (`AudioLink`, needs `pyaudio`) |
| [`docs/THREAT_MODEL.md`](./docs/THREAT_MODEL.md) | Security assumptions, mitigations, and known PoC gaps |

## Quick Start

<p align="center">
  <img src="./docs/media/terminal-quickstart.webp" alt="NetDesk installation, lint, and test terminal walkthrough" width="100%" />
</p>

```bash
# Install dependencies (add `--extra audio` for PyAudio voice relay)
uv sync --extra dev

# On the host machine (the screen being shared)
uv run python sender.py

# On the controller machine (use 127.0.0.1 to test locally)
uv run python reciever.py
```

1. On the host, enter a password, pick a monitor, and click **Start Listener** (`0.0.0.0:5001`).
2. On macOS, grant **Screen Recording** and **Accessibility** permissions when prompted.
3. On the controller, enter the host IP, port `5001`, and the password, then click **Connect**.

## Ports

| Port | Protocol | Use |
| :--- | :--- | :--- |
| `5001` | TCP | Control channel (handshake, video, input, clipboard, files) |
| `5002` | UDP | Optional encrypted microphone relay |

## Testing & CI

```bash
uv run --extra dev ruff check .
uv run --extra dev pytest -q
```

Automated tests cover handshake authentication, corrupted/malformed `Fernet` frames, key resolution, filename sanitization, audio socket cleanup, full `HostSession` loopback streaming/input/file transfer, and `HostApp` &harr; `ClientApp` GUI integration (`21 passed`).

## Status & Notes

Functional proof-of-concept verified locally over `127.0.0.1`. Manual testing is still recommended for live OS screen capture, input injection, and cross-platform behavior (macOS/Windows/Linux).

- `pyautogui.FAILSAFE` is disabled so remote corner moves do not abort sessions.
- Large file transfers share TCP `:5001` with video updates and will temporarily compete with frame streaming.
- See [`docs/THREAT_MODEL.md`](./docs/THREAT_MODEL.md) for current mitigations and known limitations.
