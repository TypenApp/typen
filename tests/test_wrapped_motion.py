"""Animated Wrapped cards and their video export."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageChops, ImageStat
from tests.test_wrapped import _controller, _report

from typen.wrapped import video
from typen.wrapped.cards import card_specs, render_card
from typen.wrapped.motion import CARD_MS, RECAP_MS, CardMotion, card_ms, count_text, wipe


def _specs() -> dict[str, dict[str, Any]]:
    return {s["id"]: s for s in card_specs(_report(), "Ada")}


@pytest.mark.parametrize(
    ("value", "half"),
    [("48,213", "24,106"), ("93.3%", "46.6%"), ("1.5 hours", "0.8 hours"), ("12 days", "6 days"),
     ("Night Owl", "Night Owl")],
)
def test_numbers_count_up_in_their_own_format(value: str, half: str) -> None:
    assert count_text(value, 0.5) == half
    assert count_text(value, 1.0) == value


def test_recap_runs_longer() -> None:
    specs = _specs()
    assert card_ms(specs["words"]) == CARD_MS and card_ms(specs["recap"]) == RECAP_MS


@pytest.mark.parametrize("shape", ["story", "square"])
def test_every_animation_lands_on_the_picture(shape: str) -> None:
    specs = _specs()
    for cid in ("intro", "words", "keystrokes", "longest", "books", "topwords", "rhythm", "bigday", "recap"):
        motion = CardMotion(specs[cid], shape, 270)
        end = motion.frame(motion.duration)
        assert end is motion.still and end.size == motion.size
        assert motion.frame(100).tobytes() != end.tobytes()
        # Just before settling, the moving pieces already sit where the picture has them.
        near = motion.frame(motion.settle - 301)
        diff = sum(ImageStat.Stat(ImageChops.difference(near, end)).mean) / 3
        assert diff < 3, (cid, diff)


def test_full_size_animation_ends_on_the_exact_card() -> None:
    spec = _specs()["words"]
    motion = CardMotion(spec, "square", 1080)
    assert motion.frame(CARD_MS).tobytes() == render_card(spec, "square").tobytes()


def test_wipe_reveals_the_next_card() -> None:
    old, new = Image.new("RGB", (100, 100), (0, 0, 0)), Image.new("RGB", (100, 100), (255, 255, 255))
    mid = wipe(old, new, 0.5)
    assert mid.getpixel((2, 50)) == (0, 0, 0) and mid.getpixel((97, 50)) == (255, 255, 255)
    back = wipe(old, new, 0.5, -1)
    assert back.getpixel((2, 50)) == (255, 255, 255) and back.getpixel((97, 50)) == (0, 0, 0)
    assert wipe(old, new, 1.0).tobytes() == new.tobytes()


class _FakeWriter:
    made: list[_FakeWriter] = []

    def __init__(self, path: Path, width: int, height: int, fps: int) -> None:
        self.path, self.size, self.fps, self.frames = path, (width, height), fps, 0
        _FakeWriter.made.append(self)

    def __enter__(self) -> _FakeWriter:
        self.path.write_bytes(b"mp4")
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def write(self, frame: Image.Image) -> None:
        assert frame.size == self.size
        self.frames += 1


def test_video_export_writes_one_file_for_a_card_or_the_deck(tmp_path: Path) -> None:
    _FakeWriter.made.clear()
    report = _report()
    calls: list[tuple[int, int]] = []
    one = video.export_video(report, tmp_path, "story", lambda d, t: calls.append((d, t)), card_id="words",
                             width=108, fps=2, writer=_FakeWriter)
    index = [s["id"] for s in card_specs(report)].index("words") + 1
    assert [p.name for p in one] == [f"typen-wrapped-{report['year']}-{index:02d}-words-story.mp4"]
    assert _FakeWriter.made[-1].frames == 10 and calls[-1] == (10, 10)
    deck = video.export_video(report, tmp_path, "square", width=108, fps=1, writer=_FakeWriter)
    assert [p.name for p in deck] == [f"typen-wrapped-{report['year']}-deck-square.mp4"]
    assert _FakeWriter.made[-1].frames == sum(card_ms(s) // 1000 for s in card_specs(report))
    assert not list(tmp_path.glob("*.part.mp4"))
    assert video.export_video(report, tmp_path, "poster", writer=_FakeWriter) == []
    assert video.export_video(report, tmp_path, "story", card_id="nope", writer=_FakeWriter) == []


def test_a_failed_video_leaves_nothing_behind(tmp_path: Path) -> None:
    class Broken(_FakeWriter):
        def write(self, frame: Image.Image) -> None:
            raise OSError("encoder")

    with pytest.raises(OSError):
        video.export_video(_report(), tmp_path, "story", card_id="intro", width=108, fps=1, writer=Broken)
    assert list(tmp_path.iterdir()) == []


def test_controller_saves_and_shares_videos_beside_pictures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real = video.export_video

    def fake(report: dict[str, Any], out: Path, shape: str, progress: Any, name: str, card_id: str | None) -> list[Path]:
        return real(report, out, shape, progress, name, card_id, width=108, fps=1, writer=_FakeWriter)

    monkeypatch.setattr(video, "export_video", fake)
    ctrl = _controller(tmp_path)
    res = ctrl.export_wrapped_cards(2025, str(tmp_path / "out"), shapes=("square",), card_id="intro", video=True)
    assert res["video"] is True and [Path(f).name for f in res["files"]] == ["typen-wrapped-2025-01-intro-square.mp4"]
    shared = ctrl.wrapped_share_files(2025, "story", card_id="intro", video=True)
    assert [p.suffix for p in shared] == [".mp4"]
    picture = ctrl.wrapped_share_files(2025, "story", card_id="intro")
    assert [p.suffix for p in picture] == [".png"] and not list(picture[0].parent.glob("*.mp4"))
    assert ctrl.wrapped_card_spec(2025, "intro") is not None and ctrl.wrapped_card_spec(2025, "nope") is None
    with pytest.raises(PermissionError):
        ctrl.export_wrapped_cards(2099, str(tmp_path / "x"), shapes=("story",), video=True)
    with pytest.raises(PermissionError):
        ctrl.wrapped_card_spec(2099, "intro")


@pytest.mark.skipif(sys.platform != "win32", reason="Media Foundation is Windows only")
def test_windows_writes_a_real_mp4(tmp_path: Path) -> None:
    if not video.video_available():
        pytest.skip("Media Foundation is not installed")
    (path,) = video.export_video(_report(), tmp_path, "square", card_id="intro", width=360, fps=4)
    data = path.read_bytes()
    assert data[4:8] == b"ftyp" and b"avc1" in data
