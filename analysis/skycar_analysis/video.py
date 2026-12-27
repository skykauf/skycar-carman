"""Sample dashcam frames locally with ffmpeg. Footage is not uploaded."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np

FRAME_W = 160
FRAME_H = 90


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def probe_video(path: Path) -> dict:
    if not ffmpeg_available():
        return {"ok": False, "error": "ffmpeg is not installed"}
    command = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=codec_name,width,height,avg_frame_rate,nb_frames",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(path),
    ]
    try:
        completed = subprocess.run(command, check=True, capture_output=True, text=True)
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        return {"ok": False, "error": str(exc)}
    import json

    payload = json.loads(completed.stdout or "{}")
    stream = (payload.get("streams") or [{}])[0]
    duration = payload.get("format", {}).get("duration")
    return {
        "ok": True,
        "codec": stream.get("codec_name"),
        "width": stream.get("width"),
        "height": stream.get("height"),
        "duration_s": float(duration) if duration not in (None, "N/A") else None,
    }


def sample_frames(path: Path, count: int = 8) -> list[np.ndarray]:
    """Return up to ``count`` RGB frames, each ``FRAME_H`` by ``FRAME_W``."""
    if count <= 0 or not ffmpeg_available():
        return []
    probe = probe_video(path)
    duration = probe.get("duration_s") or 0.0
    if duration <= 0:
        times = [0.0]
    else:
        times = [duration * (index + 0.5) / count for index in range(count)]
    frames = []
    for stamp in times:
        frame = _frame_at(path, stamp)
        if frame is not None:
            frames.append(frame)
    return frames


def _frame_at(path: Path, stamp: float) -> np.ndarray | None:
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-ss",
        f"{stamp:.3f}",
        "-i",
        str(path),
        "-frames:v",
        "1",
        "-vf",
        f"scale={FRAME_W}:{FRAME_H}",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "pipe:1",
    ]
    try:
        completed = subprocess.run(command, check=True, capture_output=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    expected = FRAME_W * FRAME_H * 3
    if len(completed.stdout) < expected:
        return None
    return np.frombuffer(completed.stdout[:expected], dtype=np.uint8).reshape(FRAME_H, FRAME_W, 3)


def write_thumbnail(frame: np.ndarray, path: Path) -> None:
    """Write a small PNG thumbnail next to the private analysis output."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # ffmpeg can encode a raw frame without an extra image library.
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{FRAME_W}x{FRAME_H}",
        "-i",
        "pipe:0",
        "-frames:v",
        "1",
        str(path),
    ]
    subprocess.run(command, check=True, input=frame.tobytes(), capture_output=True)
