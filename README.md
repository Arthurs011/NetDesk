<div align="center">

<img src="./docs/media/hero-banner.webp" alt="NetDesk — Encrypted LAN Remote Desktop Showcase (30 FPS)" width="100%" />

<br />
<br />

# NetDesk

**Encrypted LAN Remote Desktop Control in Python — Live Delta Video, Input Control, Multi-Monitor, File Push, Clipboard Sync & UDP Voice Relay**

<p>
  <a href="https://github.com/Arthurs011/NetDesk"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <img src="https://img.shields.io/badge/Transport-Fernet%20AES--128-10B981?style=for-the-badge&logo=letsencrypt&logoColor=white" alt="Fernet AES-128" />
  <img src="https://img.shields.io/badge/Auth-HMAC--SHA256%20%2B%20PBKDF2-22D3EE?style=for-the-badge" alt="HMAC-SHA256 + PBKDF2" />
  <img src="https://img.shields.io/badge/Video-30%20FPS%20Delta%20JPEG-8B5CF6?style=for-the-badge" alt="Delta JPEG" />
  <img src="https://img.shields.io/badge/Tests-21%20Passed-10B981?style=for-the-badge&logo=pytest&logoColor=white" alt="21 Tests Passing" />
  <img src="https://img.shields.io/badge/Lint-Ruff%20Clean-F59E0B?style=for-the-badge&logo=ruff&logoColor=white" alt="Ruff Clean" />
</p>

<p>
  <a href="#-live-delta-streaming--multi-monitor">Live Demo</a> •
  <a href="#-feature-overview">Features</a> •
  <a href="#-zero-trust-lan-security">Security</a> •
  <a href="#-files-clipboard--voice">Files & Audio</a> •
  <a href="#-architecture">Architecture</a> •
  <a href="#-quick-start">Quick Start</a> •
  <a href="#-testing--ci">Testing</a>
</p>

</div>

---

## ⚡ Feature Overview

<div align="center">
  <img src="./docs/media/feature-cards.png" alt="NetDesk Feature Overview" width="100%" />
</div>

| Capability | Implementation | Why It Matters |
| :--- | :--- | :--- |
| **Delta Video Engine** | `cv2.absdiff` bounding-box crop + JPEG (`q=60`) | Sends only changed screen regions; idle frames emit zero-byte heartbeats |
| **Full Input Control** | Clamped `pyautogui` mouse + shift-aware `resolve_key_event` | Smooth cursor throttling (`30ms`), scroll wheel, and guarded key up/down |
| **Multi-Monitor** | `mss` monitor enumeration + live controller switching | Switching displays automatically triggers a fresh full keyframe |
| **Zero-Plaintext Auth** | `NETDESK\x01` + `16B` salt/challenge + `HMAC-SHA256` | Password never crosses the wire; constant-time `hmac.compare_digest` |
| **Encrypted Framing** | `PBKDF2` (`200,000` iters) → `Fernet` (`AES-128-CBC` + `HMAC`) | Length-prefixed `4B` frames capped at `MAX_MESSAGE_BYTES` (`16 MiB`) |
| **File Push & Clipboard** | `64 KB` encrypted chunks + `400ms` echo-guarded poller | `sanitize_filename()` strips traversal paths and saves cleanly to `downloads/` |
| **UDP Voice Relay** | Optional `AudioLink` (`PyAudio`, `16 kHz` mono `int16`) | Full-duplex `1600 B` Fernet-encrypted datagrams over UDP `:5002` |

---

## 🖥️ Live Delta Streaming & Multi-Monitor

> **30 FPS Capture:** `sender.py` captures the selected monitor with `mss`, resizes to `1280×720`, computes `changed_region()` via `cv2.absdiff`, and streams only the dirty rectangle to `reciever.py`. Switching monitors immediately resets `prev_gray` for a clean full-frame refresh.

<div align="center">
  <img src="./docs/media/live-desktop-delta.webp" alt="NetDesk Live Delta Video Streaming and Monitor Switching (30 FPS)" width="100%" />
</div>

---

## 🔐 Zero-Trust LAN Security

> Every session begins with a 5-step challenge-response handshake in `common.py`. Keys are derived per session with `200,000` iterations of `PBKDF2-HMAC-SHA256`, and malformed/corrupted Fernet tokens are rejected cleanly via `InvalidToken` handling.

<div align="center">
  <img src="./docs/media/security-handshake.webp" alt="NetDesk Challenge-Response Handshake and Fernet Transport (30 FPS)" width="100%" />
</div>

<details>
<summary><strong>Inspect Threat Model & Security Controls</strong></summary>

- **Authentication:** `server_handshake()` sends a fresh `16B` random salt and `16B` random challenge; `client_handshake()` responds with `HMAC-SHA256(PBKDF2(password, salt), challenge)`.
- **Transport Confidentiality & Integrity:** All control messages, video crops, clipboard strings, and file chunks are wrapped in `Fernet` tokens (`AES-128-CBC` + `HMAC-SHA256`).
- **Frame & Input Guardrails:** Incoming frames are bounded by `MAX_MESSAGE_BYTES` (`16 MiB`), non-dict JSON headers are dropped, mouse coordinates are clamped to monitor bounds, keyboard names are validated against `pyautogui.KEYBOARD_KEYS`, and `allow_control` gates both mouse and keyboard execution.
- **Path Traversal Protection:** `sanitize_filename()` reduces received file names to a safe basename before writing inside `downloads/`.
- **Full Threat Model:** See [`docs/THREAT_MODEL.md`](./docs/THREAT_MODEL.md).

</details>

---

## 📦 Files, Clipboard & Voice

> Push files from either side over the encrypted control channel, share clipboard text automatically without echo loops, and toggle optional low-latency microphone relay over UDP.

<div align="center">
  <img src="./docs/media/multifeature-showcase.webp" alt="NetDesk File Transfer, Clipboard Sync, and UDP Voice Relay (30 FPS)" width="100%" />
</div>

---

## 🏗️ Architecture

<div align="center">
  <img src="./docs/media/architecture-diagram.png" alt="NetDesk System Architecture Diagram" width="100%" />
</div>

| Module | Role |
| :--- | :--- |
| [`sender.py`](./sender.py) | Host Tkinter console, per-thread `mss` capture, `cv2.absdiff` delta encoder, `pyautogui` input executor, file pusher |
| [`reciever.py`](./reciever.py) | Controller Tkinter GUI, `1280×720` live canvas compositor, input capture, monitor picker, file receiver |
| [`common.py`](./common.py) | Shared protocol constants, `PBKDF2` + `HMAC-SHA256` handshake, `Fernet` framing, `resolve_key_event`, `sanitize_filename` |
| [`audio.py`](./audio.py) | Optional full-duplex UDP voice relay (`AudioLink`) powered by `PyAudio` |
| [`tests/`](./tests) | Automated unit, loopback protocol, audio bind-safety, and Tkinter GUI integration tests |

### Network Ports

| Port | Protocol | Purpose |
| :--- | :--- | :--- |
| `5001` | **TCP** | Encrypted control channel (auth handshake, monitor list, delta JPEG frames, mouse/key input, clipboard, files) |
| `5002` | **UDP** | Optional encrypted microphone audio relay (`16 kHz` mono `int16`) |

---

## 🚀 Quick Start

<div align="center">
  <img src="./docs/media/quickstart-terminal.webp" alt="NetDesk Quick Start and Verification Terminal (30 FPS)" width="100%" />
</div>

### 1. Install dependencies with `uv`

```bash
uv sync --extra dev
```

To include optional UDP voice relay support (`pyaudio`):

```bash
uv sync --extra dev --extra audio
```

### 2. Start the Host (machine being shared)

```bash
uv run python sender.py
```

1. Enter a session password and choose which monitor to share.
2. Click **Start Listener** (listens on `0.0.0.0:5001`).
3. On macOS, grant **Screen Recording** and **Accessibility** permissions when prompted.

### 3. Start the Controller (machine doing the controlling)

```bash
uv run python reciever.py
```

1. Enter the Host IP (or `127.0.0.1` for local testing), port `5001`, and password.
2. Click **Connect**, switch monitors live from the toolbar, or toggle **Audio** / **Send File**.

---

## 🧪 Testing & CI

Automated tests cover handshake authentication, corrupted-frame handling, key mapping, filename sanitization, audio socket cleanup, full `HostSession` loopback streaming/input/file transfer, and `HostApp` ↔ `ClientApp` GUI integration:

```bash
uv run --extra dev ruff check .
uv run --extra dev pytest -q
```

- **Current verification:** `ruff check .` clean and `21` tests passing (`pytest`).
- **Manual smoke testing:** Live OS screen capture (`mss`), live input injection (`pyautogui`), and `PyAudio` microphone hardware relay still benefit from manual end-to-end verification across macOS, Windows, and Linux hosts.
- **Notes:** `pyautogui.FAILSAFE` is disabled so remote corner moves do not abort sessions. File pushes share TCP `:5001` with video frames, so large transfers temporarily compete with screen updates.

---

<div align="center">
  <sub>Built with Python • OpenCV • mss • cryptography • Pillow • Tkinter • PyAudio</sub>
</div>
