from __future__ import annotations

import array
import json
import math
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .chase import F_KEYS

DEFAULT_MIC_SOURCE = "default_input"
DEFAULT_WARN_MINUTES = 10
DEFAULT_IDLE_REMIND_SECONDS = 120
PULSE_PERIOD_SECONDS = 2.2
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm"}


def format_clock(seconds: float) -> str:
    total = max(0, int(seconds))
    minutes, secs = divmod(total, 60)
    return f"{minutes:02d}:{secs:02d}"


def default_dbd_video_dir() -> Path:
    return Path.home() / "Videos" / "DBD"


def default_state_dir() -> Path:
    return Path.home() / ".local" / "state" / "dbd-input-overlay"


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


@dataclass(frozen=True)
class RecordSnapshot:
    running: bool = False
    elapsed: float = 0.0
    over_warn: bool = False
    idle_elapsed: float = 0.0
    idle_pulsing: bool = False
    pulse: float = 0.0
    queued_uploads: int = 0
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
        self.audio_hint: str = ""
        self.status: str = ""

    @property
    def running(self) -> bool:
        return self._started_at is not None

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
                audio_hint=self.audio_hint,
                status=self.status,
            )

        idle_elapsed = max(0.0, ts - self._stopped_at)
        pulsing = idle_elapsed >= remind_sec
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
            audio_hint=self.audio_hint,
            status=self.status,
        )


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
            self._close_log()
            return code

    def start(self, monitor: str, mic_source: str = DEFAULT_MIC_SOURCE) -> tuple[bool, str]:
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
            try:
                self._log_handle = log_path.open("w", encoding="utf-8")
                self._proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=self._log_handle,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
                self._stopping = False
            except OSError as exc:
                self._close_log()
                return False, f"GSR-Start fehlgeschlagen: {exc}"
            return True, ""

    def stop(self, *, wait: bool = False) -> None:
        with self._lock:
            proc = self._proc
            if proc is None:
                return
            self._proc = None
            self._stopping = True
            log_handle = self._log_handle
            self._log_handle = None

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

    def _close_log(self) -> None:
        if self._log_handle is not None:
            try:
                self._log_handle.close()
            except OSError:
                pass
            self._log_handle = None


class AudioExperimentMonitor:
    """Experimental passive PipeWire listener for Dead by Daylight game audio.

    Logs RMS dB transitions (loadscreen silence -> match start stinger / idle)
    to audio-events.jsonl and surfaces non-destructive hints in the overlay.
    """

    def __init__(self, state_dir: Path | None = None) -> None:
        self.state_dir = state_dir or default_state_dir()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._hint: str = ""
        self._hint_until: float = 0.0
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="dbd-audio-experiment", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def current_hint(self, now: float | None = None) -> str:
        ts = time.monotonic() if now is None else now
        with self._lock:
            if self._hint and ts < self._hint_until:
                return self._hint
            self._hint = ""
            return ""

    def _set_hint(self, text: str, duration: float = 12.0) -> None:
        with self._lock:
            self._hint = text
            self._hint_until = time.monotonic() + duration

    def _log_event(self, event: str, dbfs: float, quiet_sec: float) -> None:
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            record = {
                "ts": datetime.now().isoformat(timespec="milliseconds"),
                "event": event,
                "dbfs": round(dbfs, 1),
                "quiet_sec": round(quiet_sec, 1),
            }
            with (self.state_dir / "audio-events.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
        except OSError:
            pass

    def _find_dbd_sink_input(self) -> int | None:
        try:
            res = subprocess.run(
                ["pactl", "-f", "json", "list", "sink-inputs"],
                capture_output=True,
                text=True,
                timeout=1.0,
            )
            if res.returncode != 0:
                return None
            items = json.loads(res.stdout)
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError, ValueError):
            return None

        for item in items:
            props = item.get("properties") or {}
            app_name = str(props.get("application.name", "")).lower()
            binary = str(props.get("application.process.binary", "")).lower()
            if "dead by daylight" in app_name or "deadbydaylight" in binary:
                idx = item.get("index")
                if isinstance(idx, int):
                    return idx
        return None

    def _run(self) -> None:
        # 16 kHz * 1ch * 2 bytes * 0.5s = 16000 bytes per window
        window_bytes = 16000
        while not self._stop.is_set():
            sink_idx = self._find_dbd_sink_input()
            if sink_idx is None or shutil.which("parec") is None:
                self._stop.wait(3.0)
                continue

            try:
                proc = subprocess.Popen(
                    [
                        "parec",
                        "--format=s16le",
                        "--rate=16000",
                        "--channels=1",
                        f"--monitor-stream={sink_idx}",
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
            except OSError:
                self._stop.wait(3.0)
                continue

            quiet_sec = 0.0
            burst_sec = 0.0
            armed_after_silence = False
            reported_idle = False
            try:
                assert proc.stdout is not None
                while not self._stop.is_set():
                    chunk = proc.stdout.read(window_bytes)
                    if len(chunk) < window_bytes:
                        break
                    db = rms_dbfs_s16le(chunk)
                    if db < -45.0:
                        quiet_sec += 0.5
                        burst_sec = 0.0
                        if quiet_sec >= 4.0:
                            armed_after_silence = True
                        if quiet_sec >= 15.0 and not reported_idle:
                            reported_idle = True
                            self._set_hint("♪ STILL", 10.0)
                            self._log_event("sustained_silence", db, quiet_sec)
                    else:
                        reported_idle = False
                        if armed_after_silence and db > -27.0:
                            burst_sec += 0.5
                            if burst_sec >= 1.5:
                                self._set_hint("♪ START?", 14.0)
                                self._log_event("candidate_start_after_load", db, quiet_sec)
                                armed_after_silence = False
                                quiet_sec = 0.0
                                burst_sec = 0.0
                        elif db > -34.0 and quiet_sec < 4.0:
                            quiet_sec = 0.0
            finally:
                try:
                    proc.terminate()
                    proc.wait(timeout=1.0)
                except (subprocess.TimeoutExpired, OSError):
                    proc.kill()
            self._stop.wait(1.5)
