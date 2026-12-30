"""
Wrapped videos: one card, or the whole deck played back to back, as an H.264 MP4.

The frames come from `typen.wrapped.motion`, the same timeline the viewer plays. Windows encodes
with Media Foundation; elsewhere a system `ffmpeg` is used when one is installed.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final, Protocol

from PIL import Image

from typen.wrapped.cards import SHAPES, card_file_name, card_specs
from typen.wrapped.motion import CardMotion, card_ms

VIDEO_WIDTH: Final[int] = 720
VIDEO_FPS: Final[int] = 30


class _Writer(Protocol):
    def __enter__(self) -> Any: ...
    def __exit__(self, *exc: Any) -> None: ...
    def write(self, frame: Image.Image) -> None: ...


class _FfmpegWriter:
    def __init__(self, exe: str, path: Path, width: int, height: int, fps: int) -> None:
        self._cmd = [exe, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                     "-s", f"{width}x{height}", "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264",
                     "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart", str(path)]
        self._proc: subprocess.Popen[bytes] | None = None

    def __enter__(self) -> _FfmpegWriter:
        self._proc = subprocess.Popen(self._cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return self

    def write(self, frame: Image.Image) -> None:
        assert self._proc is not None and self._proc.stdin is not None
        self._proc.stdin.write(frame.convert("RGB").tobytes())

    def __exit__(self, exc_type: type[BaseException] | None, *_: object) -> None:
        proc = self._proc
        if proc is None:
            return
        if proc.stdin is not None:
            proc.stdin.close()
        if exc_type is not None:
            proc.kill()
        code = proc.wait()
        if exc_type is None and code != 0:
            raise OSError(f"ffmpeg could not write the video (exit {code})")


def video_available() -> bool:
    if sys.platform == "win32":
        from typen.adapters.windows.video_writer import available

        return available()
    return shutil.which("ffmpeg") is not None


def _writer(path: Path, width: int, height: int, fps: int) -> _Writer:
    if sys.platform == "win32":
        from typen.adapters.windows.video_writer import Mp4Writer

        return Mp4Writer(path, width, height, fps)
    exe = shutil.which("ffmpeg")
    if exe is None:
        raise OSError("Saving videos needs ffmpeg on this computer.")
    return _FfmpegWriter(exe, path, width, height, fps)


def video_file_name(year: int, index: int, card_id: str | None, shape: str) -> str:
    if card_id is None:
        return f"typen-wrapped-{year}-deck-{shape}.mp4"
    return card_file_name(year, index, card_id, shape).removesuffix(".png") + ".mp4"


def export_video(
    report: dict[str, Any],
    out_dir: Path,
    shape: str = "story",
    progress: Callable[[int, int], None] | None = None,
    name: str = "",
    card_id: str | None = None,
    *,
    width: int = VIDEO_WIDTH,
    fps: int = VIDEO_FPS,
    writer: Callable[[Path, int, int, int], _Writer] = _writer,
) -> list[Path]:
    """Write `card_id`, or the whole deck as one video. `progress(done, total)` counts frames."""
    if shape not in SHAPES:
        return []
    specs = [(i, s) for i, s in enumerate(card_specs(report, name), start=1) if card_id is None or s["id"] == card_id]
    if not specs:
        return []
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / video_file_name(int(report["year"]), specs[0][0], card_id, shape)
    part = path.with_name(path.stem + ".part.mp4")
    full_w, full_h = SHAPES[shape]
    height = round(full_h * width / full_w)
    counts = [max(1, round(card_ms(s) * fps / 1000)) for _, s in specs]
    total = sum(counts)
    done = 0
    if progress is not None:
        progress(0, total)
    try:
        with writer(part, width, height, fps) as out:
            previous: Image.Image | None = None
            for (_, spec), count in zip(specs, counts, strict=True):
                motion = CardMotion(spec, shape, width)
                for i in range(count):
                    out.write(motion.frame(i * 1000 / fps, previous))
                    done += 1
                    if progress is not None and (done % 10 == 0 or done == total):
                        progress(done, total)
                previous = motion.still
        part.replace(path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return [path]


__all__ = ["export_video", "video_available", "video_file_name"]
