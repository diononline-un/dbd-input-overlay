from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import threading
import time
import urllib.parse
import uuid
from pathlib import Path

from .recorder import default_dbd_video_dir

DEFAULT_OBS_WS_URL = "ws://127.0.0.1:4455"


def compute_obs_v5_auth(password: str, salt: str, challenge: str) -> str:
    """Compute OBS-WebSocket v5 authentication response string."""
    secret_hash = hashlib.sha256((password + salt).encode("utf-8")).digest()
    secret = base64.b64encode(secret_hash).decode("ascii")
    auth_hash = hashlib.sha256((secret + challenge).encode("utf-8")).digest()
    return base64.b64encode(auth_hash).decode("ascii")


def encode_ws_client_text(text: str, mask_key: bytes | None = None) -> bytes:
    """Encode a masked RFC 6455 client text frame."""
    payload = text.encode("utf-8")
    mask = mask_key if (mask_key is not None and len(mask_key) == 4) else os.urandom(4)
    length = len(payload)
    header = bytearray([0x81])  # FIN=1, opcode=1 (text)
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    header.extend(mask)
    masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
    return bytes(header) + masked


def _recv_exact(sock: socket.socket, count: int) -> bytes:
    buf = bytearray()
    while len(buf) < count:
        chunk = sock.recv(count - len(buf))
        if not chunk:
            raise ConnectionError("OBS WebSocket closed unexpectedly")
        buf.extend(chunk)
    return bytes(buf)


def recv_ws_frame(sock: socket.socket) -> tuple[int, bytes]:
    """Read a single RFC 6455 frame from socket."""
    b0, b1 = _recv_exact(sock, 2)
    opcode = b0 & 0x0F
    masked = bool(b1 & 0x80)
    length = b1 & 0x7F
    if length == 126:
        (length,) = struct.unpack("!H", _recv_exact(sock, 2))
    elif length == 127:
        (length,) = struct.unpack("!Q", _recv_exact(sock, 8))
    mask = _recv_exact(sock, 4) if masked else b""
    payload = _recv_exact(sock, length) if length > 0 else b""
    if masked:
        payload = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
    return opcode, payload


class ObsWsError(Exception):
    pass


def obs_ws_request(
    request_type: str,
    request_data: dict | None = None,
    *,
    url: str = DEFAULT_OBS_WS_URL,
    password: str = "",
    timeout: float = 2.5,
) -> dict:
    """Perform a single OBS-WebSocket v5 request over stdlib TCP socket."""
    parsed = urllib.parse.urlparse(url or DEFAULT_OBS_WS_URL)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 4455
    path = parsed.path or "/"

    ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
    handshake = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {ws_key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "Sec-WebSocket-Protocol: obswebsocket.json\r\n\r\n"
    )

    try:
        sock = socket.create_connection((host, port), timeout=timeout)
    except OSError as exc:
        raise ObsWsError(f"OBS WebSocket unreachable ({host}:{port})") from exc

    try:
        sock.settimeout(timeout)
        sock.sendall(handshake.encode("ascii"))

        resp_buf = bytearray()
        while b"\r\n\r\n" not in resp_buf:
            chunk = sock.recv(1024)
            if not chunk:
                raise ObsWsError("OBS handshake failed")
            resp_buf.extend(chunk)
            if len(resp_buf) > 16384:
                raise ObsWsError("OBS handshake header too large")

        head_bytes, leftover = bytes(resp_buf).split(b"\r\n\r\n", 1)
        status_line = head_bytes.split(b"\r\n", 1)[0].decode("latin1", errors="replace")
        if " 101 " not in status_line:
            raise ObsWsError(f"OBS rejected WebSocket upgrade: {status_line}")

        if leftover:
            # Wrap socket with pre-buffered bytes if server pipelined Hello with HTTP 101
            sock = _PrefixedSocket(sock, leftover)  # type: ignore[assignment]

        def _read_json() -> dict:
            while True:
                opcode, payload = recv_ws_frame(sock)
                if opcode == 0x1:  # text
                    return json.loads(payload.decode("utf-8"))
                if opcode == 0x9:  # ping -> pong
                    pong = bytearray([0x8A, 0x80 | len(payload)]) + os.urandom(4)
                    mask = pong[-4:]
                    pong.extend(bytes(b ^ mask[i & 3] for i, b in enumerate(payload)))
                    sock.sendall(bytes(pong))
                    continue
                if opcode == 0x8:
                    raise ObsWsError("OBS closed WebSocket connection")

        hello = _read_json()
        if hello.get("op") != 0:
            raise ObsWsError("Expected OBS Hello (op 0)")
        hello_d = hello.get("d") or {}

        identify_d: dict = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth_info = hello_d.get("authentication")
        if isinstance(auth_info, dict) and auth_info.get("challenge") and auth_info.get("salt"):
            if not password:
                raise ObsWsError("OBS requires password (set OBS_WEBSOCKET_PASSWORD)")
            identify_d["authentication"] = compute_obs_v5_auth(
                password,
                str(auth_info["salt"]),
                str(auth_info["challenge"]),
            )

        sock.sendall(encode_ws_client_text(json.dumps({"op": 1, "d": identify_d})))
        identified = _read_json()
        if identified.get("op") != 2:
            raise ObsWsError("OBS authentication failed")

        req_id = uuid.uuid4().hex[:12]
        req_payload: dict = {
            "op": 6,
            "d": {
                "requestType": request_type,
                "requestId": req_id,
            },
        }
        if request_data:
            req_payload["d"]["requestData"] = request_data

        sock.sendall(encode_ws_client_text(json.dumps(req_payload)))
        while True:
            msg = _read_json()
            if msg.get("op") == 7 and (msg.get("d") or {}).get("requestId") == req_id:
                resp_d = msg["d"]
                status = resp_d.get("requestStatus") or {}
                if not status.get("result", False):
                    code = status.get("code", "")
                    comment = status.get("comment") or f"OBS error {code}"
                    raise ObsWsError(str(comment))
                return resp_d.get("responseData") or {}
    except (OSError, ValueError, KeyError) as exc:
        if isinstance(exc, ObsWsError):
            raise
        raise ObsWsError(f"OBS WebSocket error: {exc}") from exc
    finally:
        try:
            sock.close()
        except OSError:
            pass


class _PrefixedSocket:
    def __init__(self, sock: socket.socket, prefix: bytes) -> None:
        self._sock = sock
        self._buf = bytearray(prefix)

    def recv(self, count: int) -> bytes:
        if self._buf:
            take = bytes(self._buf[:count])
            del self._buf[:count]
            return take
        return self._sock.recv(count)

    def sendall(self, data: bytes) -> None:
        self._sock.sendall(data)

    def settimeout(self, value: float | None) -> None:
        self._sock.settimeout(value)

    def close(self) -> None:
        self._sock.close()


class ObsRecorder:
    """Controls OBS Studio recording over OBS-WebSocket v5 (Windows 10/11 & cross-platform)."""

    def __init__(
        self,
        url: str | None = None,
        password: str | None = None,
        base_dir: Path | None = None,
    ) -> None:
        self.url = url or os.environ.get("OBS_WEBSOCKET_URL", DEFAULT_OBS_WS_URL)
        self.password = (
            password if password is not None else os.environ.get("OBS_WEBSOCKET_PASSWORD", "")
        )
        self.base_dir = base_dir or default_dbd_video_dir()
        self.queue_dir = self.base_dir / "queue"
        self._running = False
        self._started_at: float | None = None
        self._lock = threading.Lock()

    def is_running(self) -> bool:
        with self._lock:
            return self._running

    def poll_unexpected_exit(self) -> int | None:
        return None

    def start(
        self,
        monitor: str = "",
        mic_source: str = "",
        *,
        min_seconds: int = 0,
    ) -> tuple[bool, str]:
        _ = (monitor, mic_source, min_seconds)
        try:
            status = obs_ws_request(
                "GetRecordStatus",
                url=self.url,
                password=self.password,
            )
            if not status.get("outputActive"):
                obs_ws_request(
                    "StartRecord",
                    url=self.url,
                    password=self.password,
                )
            with self._lock:
                self._running = True
                self._started_at = time.monotonic()
            return True, ""
        except ObsWsError as exc:
            with self._lock:
                self._running = False
                self._started_at = None
            return False, str(exc)

    def stop(
        self,
        *,
        wait: bool = False,
        discard: bool = False,
        min_seconds: int = 0,
    ) -> bool:
        with self._lock:
            started_at = self._started_at
            self._started_at = None

        should_discard = bool(discard) or (
            min_seconds > 0
            and started_at is not None
            and (time.monotonic() - started_at) < min_seconds
        )

        def _do_stop() -> None:
            try:
                resp = obs_ws_request(
                    "StopRecord",
                    url=self.url,
                    password=self.password,
                )
                if should_discard:
                    out_path = str(resp.get("outputPath") or "").strip()
                    if out_path:
                        try:
                            Path(out_path).unlink(missing_ok=True)
                        except OSError:
                            pass
            except ObsWsError:
                pass
            finally:
                with self._lock:
                    self._running = False

        if wait:
            _do_stop()
        else:
            threading.Thread(target=_do_stop, name="obs-stop", daemon=True).start()
        return should_discard
