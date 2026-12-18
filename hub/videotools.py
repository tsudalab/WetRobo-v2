"""Where ffmpeg is: the system's, else the one imageio-ffmpeg ships (a bench without root,
such as partnerlab, had no ffmpeg and every clip failed, 2026-11-07)."""
from __future__ import annotations

import shutil


def ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:                                   # noqa: BLE001 - the caller reports the failure
        return "ffmpeg"
