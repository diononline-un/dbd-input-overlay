#!/usr/bin/env python3
"""Inspect dual-track DBD match recordings (Track 1: Mix+Mic, Track 2: Pure DBD).

Usage:
    ./scripts/dbd-audio-inspect.py ~/Videos/DBD/queue/DBD_2026-12-18_20-00-00.mp4
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dbd_overlay.recorder import format_clock, rms_dbfs_s16le  # noqa: E402


def extract_rms_timeline(video: Path, audio_stream: int) -> list[float]:
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(video),
        "-map",
        f"0:a:{audio_stream}",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "s16le",
        "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdout is not None
    sec_bytes = 16000 * 2
    values: list[float] = []
    while True:
        buf = proc.stdout.read(sec_bytes)
        if len(buf) < 1600:
            break
        values.append(rms_dbfs_s16le(buf))
    proc.wait()
    return values


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: dbd-audio-inspect.py <DBD_recording.mp4>", file=sys.stderr)
        return 2
    if shutil.which("ffmpeg") is None:
        print("ffmpeg nicht installiert.", file=sys.stderr)
        return 1

    video = Path(sys.argv[1]).expanduser()
    if not video.is_file():
        print(f"Datei nicht gefunden: {video}", file=sys.stderr)
        return 1

    mix_db = extract_rms_timeline(video, 0)
    game_db = extract_rms_timeline(video, 1)
    if not game_db:
        print("Hinweis: Keine 2. Audiospur (reiner DBD-Sound) gefunden — nutze Spur 1.")
        game_db = mix_db

    print(f"Datei: {video.name} · Dauer: {format_clock(len(game_db))}")
    print("Suche Übergänge auf der reinen DBD-Spur (Stille/Loadscreen <-> Match/Menü):\n")

    quiet_run = 0
    for sec, db in enumerate(game_db):
        mix = mix_db[sec] if sec < len(mix_db) else -96.0
        voice_only = (mix - db) > 10.0 and mix > -32.0
        if db < -45.0:
            quiet_run += 1
            if quiet_run == 4:
                print(f"  [{format_clock(sec - 3)}] Beginn Stille/Loadscreen (< -45 dBFS)")
        else:
            if quiet_run >= 4 and db > -28.0:
                print(
                    f"  [{format_clock(sec)}] Lauter Einsatz nach {quiet_run}s Stille "
                    f"({db:5.1f} dBFS) -> Kandidat Rundenstart/Menü"
                )
            quiet_run = 0
        if voice_only and sec % 3 == 0:
            print(f"  [{format_clock(sec)}] Sprach-/Discord-Marker ohne lauten Spielsound (Mix {mix:5.1f} vs DBD {db:5.1f} dBFS)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
