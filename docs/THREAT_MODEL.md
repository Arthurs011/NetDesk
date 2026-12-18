# NetDesk Threat Model (PoC)

## Assets
- Remote desktop control channel (mouse/keyboard commands).
- Screen frames, clipboard contents, transferred files.
- Shared password and derived session keys.

## Trust boundary
- Trusted: local user on host and controller machines.
- Untrusted: LAN peers and network path.

## Current mitigations
- Password challenge-response handshake (HMAC-SHA256 over PBKDF2-derived key).
- Encrypted control messages (Fernet/PBKDF2-derived key per session salt).
- Message size cap (`MAX_MESSAGE_BYTES`) to limit memory abuse.
- Filename sanitization for received files (basename only).

## Known gaps (left for future work)
- No replay protection/nonces beyond per-session salt+challenge.
- No auth rate limiting / lockout / audit logging.
- No certificate pinning or identity beyond shared password.
- UDP audio uses shared password-derived key but lacks explicit peer authentication.
- No integrity-checked chunked file transfer resume/limits beyond message cap.
- GUI apps are not sandboxed; remote control is inherently high risk.
- No automated end-to-end GUI/input tests or cross-platform CI for macOS/Windows.
