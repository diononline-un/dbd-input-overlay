from __future__ import annotations

import array
import json
import math
import os
import re
import selectors
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .chase import F_KEYS

DEFAULT_MIC_SOURCE = "default_input"
DEFAULT_WARN_MINUTES = 10
DEFAULT_IDLE_REMIND_SECONDS = 120
DEFAULT_MIN_RECORD_SECONDS = 180
PULSE_PERIOD_SECONDS = 2.2
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm"}

# Calibrated from real dual-track DBD captures:
# - Pre-lobby join silence is 1.75s-2.00s (< -65 dBFS digital zero)
# - Match loading screen silence is 20s-35s (< -65 dBFS digital zero)
# - Active lobby, gameplay, spectate & endgame scoreboard stay >= -45 dBFS continuously
# - Post-scoreboard leave-to-menu unload silence is 3.25s (< -65 dBFS digital zero)
AUTO_START_MODES = ("prelobby", "loadscreen")
SILENCE_DB = -62.0
ACTIVE_DB = -55.0
MIN_MENU_AUDIO_SEC = 2.5
PRELOBBY_START_SEC = 1.25
LOADSCREEN_START_SEC = 6.0
TRIAL_ARM_STOP_SEC = 20.0
TRIAL_LOBBY_RETURN_ARM_SEC = 10.0
MANUAL_MIDMATCH_ARM_SEC = 60.0
UNLOAD_STOP_SEC = 2.5
GAME_EXIT_STOP_SEC = 3.0
STEAM_OVERLAY_UNMUTE_GRACE_SEC = 0.75
STEAM_OVERLAY_ACTIVE_AUDIO_RESET_SEC = 2.0
STEAM_OVERLAY_SEED_BYTES = 65536
STEAM_OVERLAY_MAX_READ_BYTES = 262144

_STEAM_CREATE_RE = re.compile(r"CreatingPopup\s+name:desktopoverlay_uid(\d+)")
_STEAM_VIS_RE = re.compile(
    r"desktopoverlay_uid(\d+)[^:\n]*:\s*(?:"
    r"WasHidden\s+([01]):\s*\([^)]*\)\s*(\d+)x(\d+)"
    r"|Applying safe browser shutdown"
    r")"
)


def format_clock(seconds: float) -> str:
    total = max(0, int(seconds))
    minutes, secs = divmod(total, 60)
    return f"{minutes:02d}:{secs:02d}"


def format_min_threshold_badge(min_seconds: int) -> str:
    sec = max(0, int(min_seconds))
    if sec <= 0:
        return ""
    if sec % 60 == 0:
        return f"DEL <{sec // 60}M"
    if sec >= 60 and sec % 30 == 0:
        return f"DEL <{sec / 60.0:.1f}M"
    return f"DEL <{sec}S"


def default_dbd_video_dir() -> Path:
    return Path.home() / "Videos" / "DBD"


def default_state_dir() -> Path:
    return Path.home() / ".local" / "state" / "entity-tracker-hud"


def count_queued_uploads(queue_dir: Path) -> int:
    try:
        return sum(
            1
            for entry in queue_dir.iterdir()
            if entry.is_file()
            and not entry.name.startswith(".")
            and entry.suffix.lower() in VIDEO_EXTENSIONS
        )
    except OSError:
        return 0


def rms_dbfs_s16le(pcm_bytes: bytes) -> float:
    sample_count = len(pcm_bytes) // 2
    if sample_count <= 0:
        return -96.0
    samples = array.array("h")
    samples.frombytes(pcm_bytes[: sample_count * 2])
    if sys.byteorder != "little":
        samples.byteswap()
    mean_sq = sum(sample * sample for sample in samples) / sample_count
    if mean_sq <= 1.0:
        return -96.0
    return max(-96.0, 20.0 * math.log10(math.sqrt(mean_sq) / 32768.0))


def is_dbd_focused() -> bool:
    """Check if Dead by Daylight is focused on the active platform (fallback True)."""
    if sys.platform == "win32":
        from .platform_windows import is_dbd_focused as _win_focused

        return _win_focused()
    from .platform_linux import is_dbd_focused as _linux_focused

    return _linux_focused()


def default_steam_webhelper_log() -> Path | None:
    """Locate Steam's active logs/webhelper.txt across Linux (native/Flatpak) and Windows."""
    env_override = os.environ.get("DBD_STEAM_WEBHELPER_LOG", "").strip()
    if env_override:
        candidate = Path(env_override).expanduser()
        return candidate if candidate.is_file() else None

    candidates: list[Path] = []
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                steam_path, _ = winreg.QueryValueEx(key, "SteamPath")
                if steam_path:
                    candidates.append(Path(str(steam_path)) / "logs" / "webhelper.txt")
        except OSError:
            pass
        for env_key, fallback in (
            ("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            ("ProgramFiles", r"C:\Program Files"),
        ):
            base = os.environ.get(env_key) or fallback
            candidates.append(Path(base) / "Steam" / "logs" / "webhelper.txt")
    else:
        home = Path.home()
        candidates.extend(
            (
                home / ".local" / "share" / "Steam" / "logs" / "webhelper.txt",
                home / ".steam" / "steam" / "logs" / "webhelper.txt",
                home / ".steam" / "root" / "logs" / "webhelper.txt",
                home
                / ".var"
                / "app"
                / "com.valvesoftware.Steam"
                / ".local"
                / "share"
                / "Steam"
                / "logs"
                / "webhelper.txt",
            )
        )

    best_path: Path | None = None
    best_mtime = -1.0
    seen: set[Path] = set()
    for path in candidates:
        try:
            resolved = path.resolve()
            if resolved in seen or not resolved.is_file():
                continue
            seen.add(resolved)
            mtime = resolved.stat().st_mtime
            if mtime > best_mtime:
                best_mtime = mtime
                best_path = resolved
        except OSError:
            continue
    return best_path


class SteamOverlayTracker:
    """Tracks Steam In-Game Overlay visibility from Steam's CEF webhelper.txt log.

    Dead by Daylight hardcodes a Wwise mute on Steamworks GameOverlayActivated_t
    even when MuteOnFocusLost=False, muting audio on both Shift+Tab and in-lobby
    Steam profile views. Tailing desktopoverlay_uid WasHidden 0/1 lines lets the
    silence gate pause cleanly without touching the game process.
    """

    def __init__(self, log_path: Path | None = None, *, auto_discover: bool = True) -> None:
        self._explicit_path = log_path
        self._auto_discover = auto_discover
        self._log_path: Path | None = log_path
        self._last_discover: float = -10.0
        self._inode: int | None = None
        self._offset: int = 0
        self._partial: str = ""
        self._open_uids: set[str] = set()
        self._opened_at: float = 0.0
        self._unmute_grace_until: float = 0.0

    def notify_active_audio(self, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        self._unmute_grace_until = 0.0
        if self._open_uids and (ts - self._opened_at) >= STEAM_OVERLAY_ACTIVE_AUDIO_RESET_SEC:
            self._open_uids.clear()

    def is_active(self, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        self._poll(ts)
        return bool(self._open_uids) or ts < self._unmute_grace_until

    def _resolve_path(self, ts: float) -> Path | None:
        if self._explicit_path is not None:
            return self._explicit_path if self._explicit_path.is_file() else None
        if self._log_path is not None and self._log_path.is_file():
            return self._log_path
        if not self._auto_discover or (ts - self._last_discover) < 5.0:
            return None
        self._last_discover = ts
        self._log_path = default_steam_webhelper_log()
        return self._log_path

    def _poll(self, ts: float) -> None:
        path = self._resolve_path(ts)
        if path is None:
            return
        try:
            st = path.stat()
        except OSError:
            return

        seeding = self._inode is None
        if seeding:
            start = max(0, st.st_size - STEAM_OVERLAY_SEED_BYTES)
            self._inode = st.st_ino
            self._offset = start
            self._partial = ""
        elif st.st_ino != self._inode or st.st_size < self._offset:
            # Rotated to webhelper.previous.txt: keep _open_uids across rotation.
            self._inode = st.st_ino
            self._offset = 0
            self._partial = ""

        if st.st_size <= self._offset:
            return

        drop_first_partial = seeding and self._offset > 0
        if (st.st_size - self._offset) > STEAM_OVERLAY_MAX_READ_BYTES:
            self._offset = max(0, st.st_size - STEAM_OVERLAY_SEED_BYTES)
            self._partial = ""
            drop_first_partial = True

        try:
            with path.open("rb") as fh:
                fh.seek(self._offset)
                raw = fh.read(st.st_size - self._offset)
        except OSError:
            return

        self._offset += len(raw)
        text = self._partial + raw.decode("utf-8", errors="replace")
        if drop_first_partial:
            nl = text.find("\n")
            if nl == -1:
                self._partial = ""
                return
            text = text[nl + 1 :]

        if "\n" not in text:
            self._partial = text[-4096:]
            return

        lines = text.split("\n")
        self._partial = lines.pop()
        for line in lines:
            if "desktopoverlay_uid" not in line:
                continue
            if _STEAM_CREATE_RE.search(line):
                self._open_uids.clear()
                continue
            vis = _STEAM_VIS_RE.search(line)
            if vis is None:
                continue
            uid, hidden, w_str, h_str = vis.groups()
            if hidden == "0":
                if int(w_str) > 0 and int(h_str) > 0:
                    self._open_uids.add(uid)
                    self._opened_at = ts
                    self._unmute_grace_until = 0.0
            else:
                was_open = bool(self._open_uids)
                self._open_uids.discard(uid)
                if was_open and not self._open_uids and not seeding:
                    self._unmute_grace_until = ts + STEAM_OVERLAY_UNMUTE_GRACE_SEC


@dataclass(frozen=True)
class RecordSnapshot:
    running: bool = False
    elapsed: float = 0.0
    over_warn: bool = False
    idle_elapsed: float = 0.0
    idle_pulsing: bool = False
    pulse: float = 0.0
    queued_uploads: int = 0
    auto_mode: bool = False
    auto_armed: bool = False
    audio_hint: str = ""
    status: str = ""


class RecordState:
    """Match recording timer, >10m color warning, and 2m no-recording pulse."""

    def __init__(self, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        self._started_at: float | None = None
        self._stopped_at: float = ts
        self._hotkey_sources: dict[str, set[str]] = {}
        self._mod_sources: dict[str, set[str]] = {}
        self.queued_uploads: int = 0
        self.auto_armed: bool = False
        self.audio_hint: str = ""
        self.status: str = ""

    @property
    def running(self) -> bool:
        return self._started_at is not None

    def current_elapsed(self, now: float | None = None) -> float:
        if self._started_at is None:
            return 0.0
        ts = time.monotonic() if now is None else now
        return max(0.0, ts - self._started_at)

    def handle_modifier(self, name: str, pressed: bool, source: str = "default") -> None:
        if pressed:
            self._mod_sources.setdefault(name, set()).add(source)
            return
        sources = self._mod_sources.get(name)
        if sources is None:
            return
        sources.discard(source)
        if not sources:
            self._mod_sources.pop(name, None)

    def handle_hotkey(
        self,
        key: str,
        pressed: bool,
        source: str = "default",
        *,
        toggle_key: str = "F4",
    ) -> str | None:
        if key not in F_KEYS:
            return None
        if not pressed:
            sources = self._hotkey_sources.get(key)
            if sources is not None:
                sources.discard(source)
                if not sources:
                    self._hotkey_sources.pop(key, None)
            return None

        sources = self._hotkey_sources.setdefault(key, set())
        was_down = bool(sources)
        sources.add(source)
        if was_down or self._mod_sources:
            return None

        if key == toggle_key:
            return "stop" if self.running else "start"
        return None

    def mark_started(self, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        self._started_at = ts
        self.status = ""

    def mark_stopped(self, now: float | None = None, status: str = "") -> None:
        ts = time.monotonic() if now is None else now
        self._started_at = None
        self._stopped_at = ts
        self.status = status

    def seed_demo(self, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        self._started_at = ts - 614.0
        self.queued_uploads = 1

    def snapshot(
        self,
        now: float | None = None,
        *,
        warn_minutes: int = DEFAULT_WARN_MINUTES,
        idle_remind_seconds: int = DEFAULT_IDLE_REMIND_SECONDS,
        auto_mode: bool = False,
    ) -> RecordSnapshot:
        ts = time.monotonic() if now is None else now
        warn_sec = max(1, int(warn_minutes)) * 60.0
        remind_sec = max(5, int(idle_remind_seconds))

        if self._started_at is not None:
            elapsed = max(0.0, ts - self._started_at)
            return RecordSnapshot(
                running=True,
                elapsed=elapsed,
                over_warn=elapsed >= warn_sec,
                idle_elapsed=0.0,
                idle_pulsing=False,
                pulse=0.0,
                queued_uploads=self.queued_uploads,
                auto_mode=auto_mode,
                auto_armed=self.auto_armed,
                audio_hint=self.audio_hint,
                status=self.status,
            )

        idle_elapsed = max(0.0, ts - self._stopped_at)
        # In Auto-Record mode, waiting in matchmaking lobby is expected — no red alarm pulse.
        pulsing = (not auto_mode) and idle_elapsed >= remind_sec
        pulse = 0.0
        if pulsing:
            phase = ((idle_elapsed - remind_sec) / PULSE_PERIOD_SECONDS) * 2.0 * math.pi
            pulse = 0.5 - 0.5 * math.cos(phase)

        return RecordSnapshot(
            running=False,
            elapsed=0.0,
            over_warn=False,
            idle_elapsed=idle_elapsed,
            idle_pulsing=pulsing,
            pulse=pulse,
            queued_uploads=self.queued_uploads,
            auto_mode=auto_mode,
            auto_armed=self.auto_armed,
            audio_hint=self.audio_hint,
            status=self.status,
        )


class AutoRecordEngine:
    """Deterministic DBD silence-gate state machine for auto-start and auto-stop."""

    def __init__(self) -> None:
        self.seen_game_audio_sec: float = 0.0
        self.silence_sec: float = 0.0
        self.passed_loadscreen: bool = False
        self.trial_audio_sec: float = 0.0
        self.loud_match_sec: float = 0.0
        self.stop_armed: bool = False
        self.in_trial: bool = False
        self.pending_phase: str | None = None
        self.missing_game_sec: float = 0.0
        self.manual_stop_cooldown: bool = False
        self._ignoring_silence: bool = False

    def pop_phase(self) -> str | None:
        phase = self.pending_phase
        self.pending_phase = None
        return phase

    def on_manual_toggle(self, started: bool) -> None:
        self.silence_sec = 0.0
        self.passed_loadscreen = False
        self.trial_audio_sec = 0.0
        self.loud_match_sec = 0.0
        self.stop_armed = False
        self.in_trial = False
        self.missing_game_sec = 0.0
        self.manual_stop_cooldown = not started
        self._ignoring_silence = False

    def _reset_after_stop(self) -> None:
        self.seen_game_audio_sec = 0.0
        self.silence_sec = 0.0
        self.passed_loadscreen = False
        self.trial_audio_sec = 0.0
        self.loud_match_sec = 0.0
        self.stop_armed = False
        self.in_trial = False
        self.missing_game_sec = 0.0
        self.manual_stop_cooldown = False
        self._ignoring_silence = False

    def step(
        self,
        dbfs: float,
        dt: float,
        *,
        recording: bool,
        dbd_running: bool = True,
        ignore_silence: bool = False,
        start_mode: str = "prelobby",
    ) -> str | None:
        if not dbd_running:
            self.silence_sec = 0.0
            if self.passed_loadscreen or self.stop_armed or self.in_trial:
                self.missing_game_sec += dt
                if self.missing_game_sec >= GAME_EXIT_STOP_SEC:
                    had_trial = self.in_trial or self.passed_loadscreen or self.stop_armed
                    was_rec = recording and (self.passed_loadscreen or self.stop_armed)
                    self._reset_after_stop()
                    if had_trial:
                        self.pending_phase = "lobby_return"
                    if was_rec:
                        return "stop"
            return None

        self.missing_game_sec = 0.0

        if dbfs > ACTIVE_DB:
            self._ignoring_silence = False
            self.seen_game_audio_sec += dt
            self.silence_sec = 0.0
            self.manual_stop_cooldown = False
            if self.passed_loadscreen:
                was_zero = self.trial_audio_sec == 0.0
                self.trial_audio_sec += dt
                if was_zero:
                    self.in_trial = True
                    self.pending_phase = "trial_spawn"
                if recording and self.trial_audio_sec >= TRIAL_ARM_STOP_SEC:
                    self.stop_armed = True
            if recording and dbfs > -33.0:
                self.loud_match_sec += dt
                if self.loud_match_sec >= MANUAL_MIDMATCH_ARM_SEC:
                    self.stop_armed = True
            return None

        if dbfs < SILENCE_DB:
            if ignore_silence:
                if not self._ignoring_silence and self.silence_sec < PRELOBBY_START_SEC:
                    self.silence_sec = 0.0
                self._ignoring_silence = True
                return None
            self._ignoring_silence = False
            self.silence_sec += dt

            if recording and self.stop_armed and self.silence_sec >= UNLOAD_STOP_SEC:
                self._reset_after_stop()
                self.pending_phase = "lobby_return"
                return "stop"

            if (
                not recording
                and self.in_trial
                and self.trial_audio_sec >= TRIAL_LOBBY_RETURN_ARM_SEC
                and self.silence_sec >= UNLOAD_STOP_SEC
            ):
                self._reset_after_stop()
                self.pending_phase = "lobby_return"
                return None

            if self.seen_game_audio_sec >= MIN_MENU_AUDIO_SEC and not self.manual_stop_cooldown:
                if not self.passed_loadscreen and self.silence_sec >= LOADSCREEN_START_SEC:
                    self.passed_loadscreen = True
                    self.trial_audio_sec = 0.0
                    self.in_trial = False
                    if not recording:
                        return "start"
                elif (
                    not self.passed_loadscreen
                    and start_mode == "prelobby"
                    and not recording
                    and self.silence_sec >= PRELOBBY_START_SEC
                ):
                    return "start"

        return None


def _resolve_mic_input(preferred_source: str = DEFAULT_MIC_SOURCE) -> str:
    clean = preferred_source.strip()
    if not clean or clean == "default_input":
        return "default_input"
    if clean.startswith("device:"):
        clean = clean.removeprefix("device:")
    try:
        res = subprocess.run(
            ["pactl", "list", "sources", "short"],
            capture_output=True,
            text=True,
            timeout=0.8,
        )
        if res.returncode == 0 and clean in res.stdout:
            return f"device:{clean}"
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    return "default_input"


class GsrRecorder:
    """Spawns a dedicated gpu-screen-recorder process alongside gsr-ui replay."""

    def __init__(
        self,
        base_dir: Path | None = None,
        post_save_script: Path | None = None,
        state_dir: Path | None = None,
    ) -> None:
        self.base_dir = base_dir or default_dbd_video_dir()
        self.recording_dir = self.base_dir / "recording"
        self.queue_dir = self.base_dir / "queue"
        self.state_dir = state_dir or default_state_dir()
        default_hook = Path(__file__).resolve().parent.parent / "scripts" / "dbd-post-save.sh"
        self.post_save_script = post_save_script or default_hook
        self._proc: subprocess.Popen | None = None
        self._log_handle = None
        self._output_file: Path | None = None
        self._started_at: float | None = None
        self._stopping = False
        self._lock = threading.Lock()

    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def poll_unexpected_exit(self) -> int | None:
        with self._lock:
            if self._proc is None or self._stopping:
                return None
            code = self._proc.poll()
            if code is None:
                return None
            self._proc = None
            self._output_file = None
            self._started_at = None
            self._close_log()
            return code

    def start(
        self,
        monitor: str,
        mic_source: str = DEFAULT_MIC_SOURCE,
        *,
        min_seconds: int = 0,
    ) -> tuple[bool, str]:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return True, ""
            if shutil.which("gpu-screen-recorder") is None:
                return False, "gpu-screen-recorder fehlt"

            try:
                self.recording_dir.mkdir(parents=True, exist_ok=True)
                self.queue_dir.mkdir(parents=True, exist_ok=True)
                self.state_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                return False, f"Ordnerfehler: {exc}"

            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            output_file = self.recording_dir / f"DBD_{stamp}.mp4"
            target = monitor.strip() or "DP-1"
            mic_arg = _resolve_mic_input(mic_source)

            # Track 1 (default): DBD + Discord voice/UI + mic for normal playback & YouTube.
            # Track 2: isolated DBD game audio for audio-trigger calibration & auto-cutting.
            mixed_track = (
                f"app:Dead by Daylight|app:WEBRTC VoiceEngine|app:discord|{mic_arg}"
            )
            cmd = [
                "gpu-screen-recorder",
                "-w",
                target,
                "-s",
                "1920x1080",
                "-f",
                "60",
                "-k",
                "hevc_10bit",
                "-bm",
                "qp",
                "-q",
                "ultra",
                "-c",
                "mp4",
                "-cursor",
                "yes",
                "-a",
                mixed_track,
                "-a",
                "app:Dead by Daylight",
            ]
            if self.post_save_script.is_file():
                cmd.extend(["-sc", str(self.post_save_script)])
            cmd.extend(["-o", str(output_file)])

            self._close_log()
            log_path = self.state_dir / "gsr.log"
            proc_env = os.environ.copy()
            proc_env["DBD_MIN_DURATION_SEC"] = str(max(0, int(min_seconds)))
            try:
                self._log_handle = log_path.open("w", encoding="utf-8")
                self._proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=self._log_handle,
                    stderr=subprocess.STDOUT,
                    env=proc_env,
                    start_new_session=True,
                )
                self._output_file = output_file
                self._started_at = time.monotonic()
                self._stopping = False
            except OSError as exc:
                self._close_log()
                return False, f"GSR-Start fehlgeschlagen: {exc}"
            return True, ""

    def stop(
        self,
        *,
        wait: bool = False,
        discard: bool = False,
        min_seconds: int = 0,
    ) -> bool:
        with self._lock:
            proc = self._proc
            if proc is None:
                return False
            output_file = self._output_file
            started_at = self._started_at
            self._proc = None
            self._output_file = None
            self._started_at = None
            self._stopping = True
            log_handle = self._log_handle
            self._log_handle = None

        should_discard = bool(discard) or (
            min_seconds > 0
            and started_at is not None
            and (time.monotonic() - started_at) < min_seconds
        )
        discard_marker: Path | None = None
        if should_discard and output_file is not None:
            discard_marker = output_file.with_name(output_file.name + ".discard")
            try:
                discard_marker.parent.mkdir(parents=True, exist_ok=True)
                discard_marker.write_bytes(b"1")
            except OSError:
                pass

        def _finalize() -> None:
            try:
                if proc.poll() is None:
                    proc.send_signal(signal.SIGINT)
                    proc.wait(timeout=8.0)
            except subprocess.TimeoutExpired:
                try:
                    proc.terminate()
                    proc.wait(timeout=2.0)
                except (subprocess.TimeoutExpired, OSError):
                    proc.kill()
            except OSError:
                pass
            finally:
                if should_discard and output_file is not None:
                    for path in (
                        output_file,
                        discard_marker,
                        self.queue_dir / output_file.name,
                    ):
                        if path is not None:
                            try:
                                path.unlink(missing_ok=True)
                            except OSError:
                                pass
                if log_handle is not None:
                    try:
                        log_handle.close()
                    except OSError:
                        pass
                with self._lock:
                    self._stopping = False

        if wait:
            _finalize()
        else:
            threading.Thread(target=_finalize, name="gsr-stop", daemon=True).start()
        return should_discard

    def _close_log(self) -> None:
        if self._log_handle is not None:
            try:
                self._log_handle.close()
            except OSError:
                pass
            self._log_handle = None


class AudioAutoMonitor:
    """Monitors all Dead by Daylight PipeWire sink-inputs for auto-start/stop."""

    def __init__(
        self,
        is_recording: Callable[[], bool] | None = None,
        on_trigger: Callable[[str], None] | None = None,
        on_phase: Callable[[str], None] | None = None,
        record_enabled: Callable[[], bool] | None = None,
        state_dir: Path | None = None,
        start_mode: str = "prelobby",
    ) -> None:
        self.state_dir = state_dir or default_state_dir()
        self._is_recording = is_recording or (lambda: False)
        self._on_trigger = on_trigger
        self._on_phase = on_phase
        self._record_enabled = record_enabled
        self._start_mode = start_mode if start_mode in AUTO_START_MODES else "prelobby"
        self.engine = AutoRecordEngine()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._hint: str = ""
        self._hint_until: float = 0.0
        self._connected: bool = False
        self._unfocused_has_audio: bool = False
        self._steam_overlay = SteamOverlayTracker()
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="dbd-audio-auto", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def notify_manual_toggle(self, started: bool) -> None:
        with self._lock:
            self.engine.on_manual_toggle(started)

    def set_start_mode(self, mode: str) -> None:
        with self._lock:
            if mode in AUTO_START_MODES:
                self._start_mode = mode

    def is_connected(self) -> bool:
        with self._lock:
            return self._connected

    def current_hint(self, now: float | None = None) -> str:
        ts = time.monotonic() if now is None else now
        with self._lock:
            if self._hint and ts < self._hint_until:
                return self._hint
            self._hint = ""
            return ""

    def set_hint(self, text: str, duration: float = 8.0) -> None:
        self._set_hint(text, duration)

    def _set_hint(self, text: str, duration: float = 8.0) -> None:
        with self._lock:
            self._hint = text
            self._hint_until = time.monotonic() + duration

    def _log_event(self, event: str, dbfs: float, silence_sec: float) -> None:
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            record = {
                "ts": datetime.now().isoformat(timespec="milliseconds"),
                "event": event,
                "dbfs": round(dbfs, 1),
                "silence_sec": round(silence_sec, 2),
            }
            with (self.state_dir / "audio-events.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
        except OSError:
            pass

    @staticmethod
    def find_dbd_sink_inputs() -> list[int]:
        try:
            res = subprocess.run(
                ["pactl", "-f", "json", "list", "sink-inputs"],
                capture_output=True,
                text=True,
                timeout=1.0,
            )
            if res.returncode != 0:
                return []
            items = json.loads(res.stdout)
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError, ValueError):
            return []

        found: list[int] = []
        for item in items:
            props = item.get("properties") or {}
            app_name = str(props.get("application.name", "")).lower()
            binary = str(props.get("application.process.binary", "")).lower()
            node_name = str(props.get("node.name", "")).lower()
            if (
                "dead by daylight" in app_name
                or "dead by daylight" in node_name
                or "deadbydaylight" in binary
            ):
                idx = item.get("index")
                if isinstance(idx, int):
                    found.append(idx)
        return found

    def _run(self) -> None:
        if shutil.which("parec") is None:
            return

        selector = selectors.DefaultSelector()
        streams: dict[int, subprocess.Popen] = {}
        buffers: dict[int, bytearray] = {}
        last_scan = 0.0
        last_focus_probe = 0.0

        def _close_stream(idx: int) -> None:
            proc = streams.pop(idx, None)
            buffers.pop(idx, None)
            if proc is None:
                return
            if proc.stdout is not None:
                try:
                    selector.unregister(proc.stdout)
                except (KeyError, ValueError, OSError):
                    pass
            try:
                proc.terminate()
                proc.wait(timeout=0.5)
            except (subprocess.TimeoutExpired, OSError):
                try:
                    proc.kill()
                except OSError:
                    pass

        try:
            while not self._stop.is_set():
                now = time.monotonic()
                if now - last_scan >= 2.5:
                    last_scan = now
                    wanted = set(self.find_dbd_sink_inputs())
                    for existing in list(streams):
                        if existing not in wanted or streams[existing].poll() is not None:
                            _close_stream(existing)
                    for idx in wanted:
                        if idx in streams:
                            continue
                        try:
                            proc = subprocess.Popen(
                                [
                                    "parec",
                                    "--format=s16le",
                                    "--rate=16000",
                                    "--channels=1",
                                    "--latency-msec=40",
                                    f"--monitor-stream={idx}",
                                ],
                                stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL,
                            )
                            assert proc.stdout is not None
                            os.set_blocking(proc.stdout.fileno(), False)
                            selector.register(proc.stdout, selectors.EVENT_READ, idx)
                            streams[idx] = proc
                            buffers[idx] = bytearray()
                        except OSError:
                            pass
                    with self._lock:
                        self._connected = bool(streams)

                if not streams:
                    rec_now = self._is_recording()
                    with self._lock:
                        action = self.engine.step(
                            -96.0,
                            0.25,
                            recording=rec_now,
                            dbd_running=False,
                            start_mode=self._start_mode,
                        )
                        phase = self.engine.pop_phase()
                    if phase is not None and self._on_phase is not None:
                        self._log_event(f"phase_{phase}", -96.0, 0.0)
                        self._on_phase(phase)
                    rec_active = self._record_enabled() if self._record_enabled is not None else True
                    if action == "stop" and self._on_trigger is not None and rec_active:
                        self._set_hint("AUTO STOP", 8.0)
                        self._log_event("auto_stop_game_exit", -96.0, 0.0)
                        self._on_trigger("stop")
                    self._stop.wait(0.25)
                    continue

                window_end = time.monotonic() + 0.25
                while not self._stop.is_set():
                    rem = window_end - time.monotonic()
                    if rem <= 0:
                        break
                    for key, _ in selector.select(timeout=min(0.08, rem)):
                        idx = key.data
                        fd = key.fd
                        try:
                            chunk = os.read(fd, 32768)
                        except BlockingIOError:
                            continue
                        except OSError:
                            chunk = b""
                        if not chunk:
                            _close_stream(idx)
                        elif idx in buffers:
                            buffers[idx].extend(chunk)

                if self._stop.is_set():
                    break

                max_db = -96.0
                for idx, buf in buffers.items():
                    if len(buf) >= 400:
                        max_db = max(max_db, rms_dbfs_s16le(bytes(buf)))
                    buf.clear()

                t_now = time.monotonic()
                if max_db > ACTIVE_DB:
                    self._steam_overlay.notify_active_audio(t_now)

                # Learn automatically whether DBD plays audio while unfocused.
                if not self._unfocused_has_audio and max_db > ACTIVE_DB:
                    if t_now - last_focus_probe >= 2.0:
                        last_focus_probe = t_now
                        if not is_dbd_focused():
                            self._unfocused_has_audio = True

                ignore_silence = self._steam_overlay.is_active(t_now)
                if not ignore_silence and max_db < SILENCE_DB and not self._unfocused_has_audio:
                    if not is_dbd_focused():
                        ignore_silence = True

                rec_now = self._is_recording()
                with self._lock:
                    sil_before = self.engine.silence_sec
                    mode_now = self._start_mode
                    action = self.engine.step(
                        max_db,
                        0.25,
                        recording=rec_now,
                        dbd_running=True,
                        ignore_silence=ignore_silence,
                        start_mode=mode_now,
                    )
                    phase = self.engine.pop_phase()
                    sil_after = self.engine.silence_sec

                if phase is not None and self._on_phase is not None:
                    self._log_event(f"phase_{phase}", max_db, sil_before)
                    self._on_phase(phase)

                rec_active = self._record_enabled() if self._record_enabled is not None else True
                if action == "start" and self._on_trigger is not None and rec_active:
                    self._set_hint("AUTO REC", 8.0)
                    self._log_event(f"auto_start_{mode_now}", max_db, sil_after)
                    self._on_trigger("start")
                elif action == "stop" and self._on_trigger is not None and rec_active:
                    self._set_hint("AUTO SAVE", 8.0)
                    self._log_event("auto_stop_leave_lobby", max_db, sil_before + 0.25)
                    self._on_trigger("stop")
        finally:
            for idx in list(streams):
                _close_stream(idx)
            selector.close()
            with self._lock:
                self._connected = False
