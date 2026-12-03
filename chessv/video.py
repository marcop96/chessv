"""Frame extraction with ffmpeg."""
from __future__ import annotations

import glob
import os
import shutil
import subprocess


def require_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError(
            "ffmpeg not found. Install it (macOS: `brew install ffmpeg`, "
            "Debian: `apt install ffmpeg`) or pass --frames-dir with pre-extracted frames."
        )
    return exe


def probe_duration(video: str) -> float:
    exe = shutil.which("ffprobe")
    if not exe:
        return 0.0
    out = subprocess.run(
        [exe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", video],
        capture_output=True, text=True, check=False,
    ).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def extract_frames(video: str, outdir: str, fps: float = 4.0, width: int | None = 720) -> list[str]:
    """Sample `fps` frames per second into outdir/f_%04d.jpg and return the paths."""
    if os.path.isdir(outdir) and glob.glob(os.path.join(outdir, "f_*.jpg")):
        return sorted(glob.glob(os.path.join(outdir, "f_*.jpg")))
    os.makedirs(outdir, exist_ok=True)
    vf = f"fps={fps}"
    if width:
        vf += f",scale={width}:-2"
    subprocess.run(
        [require_ffmpeg(), "-y", "-loglevel", "error", "-i", video,
         "-vf", vf, "-q:v", "2", os.path.join(outdir, "f_%04d.jpg")],
        check=True,
    )
    frames = sorted(glob.glob(os.path.join(outdir, "f_*.jpg")))
    if not frames:
        raise RuntimeError(f"no frames extracted from {video}")
    return frames
