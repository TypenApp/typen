"""
Animated Wrapped cards. One timeline drives both the in-app viewer and the exported videos.

`CardMotion` paints every piece of a card once onto its own transparent layer, then `frame(ms)`
composes them: pieces rise, pop, drop or grow in one after another, numbers count up, the
background shape drifts and the footer squiggle draws itself in. The last stretch of every card
is exactly `render_card`, so the animation always lands on the picture people can save.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Final

from PIL import Image, ImageDraw

from typen.wrapped import cards as C

CARD_MS: Final[int] = 5000
RECAP_MS: Final[int] = 7000
TRANSITION_MS: Final[int] = 420
HOLD_MS: Final[int] = 500  # the finished card rests this long before the next one
_BLEND_MS: Final[int] = 300  # crossfade onto the exact picture just before the hold

_NUMBER = re.compile(r"^(\d[\d,]*)(?:\.(\d+))?(\D*)$")
_NO_COUNT: Final[frozenset[str]] = frozenset({"intro", "rescued", "longest", "app", "pack", "spelling", "persona"})


def card_ms(spec: dict[str, Any]) -> int:
    return RECAP_MS if spec.get("id") == "recap" else CARD_MS


def count_text(value: str, progress: float) -> str:
    """`value` counted part of the way up, in the same format: '48,213', '93.3%', '1.5 hours'."""
    match = _NUMBER.match(value)
    if match is None or progress >= 1:
        return value
    whole, frac, rest = match.group(1), match.group(2) or "", match.group(3)
    target = float(whole.replace(",", "") + ("." + frac if frac else ""))
    now = target * max(0.0, progress)
    text = f"{now:,.{len(frac)}f}" if "," in whole else f"{now:.{len(frac)}f}"
    return text + rest


def _clamp(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def _out(x: float) -> float:
    x = _clamp(x)
    return 1 - (1 - x) ** 3


def _in_out(x: float) -> float:
    x = _clamp(x)
    return 4 * x**3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def _back(x: float) -> float:
    x = _clamp(x)
    c1 = 1.4
    return 1 + (c1 + 1) * (x - 1) ** 3 + c1 * (x - 1) ** 2


_FADE: dict[int, list[int]] = {}


def _faded(img: Image.Image, alpha: float) -> Image.Image:
    level = round(_clamp(alpha) * 32)
    if level >= 32:
        return img
    lut = _FADE.get(level)
    if lut is None:
        lut = _FADE[level] = [round(v * level / 32) for v in range(256)]
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lut))
    return out


@dataclass(slots=True)
class _Layer:
    img: Image.Image
    x: int
    y: int
    motion: str
    start: float
    dur: float
    count: Callable[[float], tuple[Image.Image, int, int]] | None = None
    cache: dict[int, tuple[Image.Image, int, int]] = field(default_factory=dict)


class _Stage:
    """A full-size transparent canvas that pieces are painted on, then lifted off and scaled."""

    def __init__(self, size: tuple[int, int], scale: float) -> None:
        self.img = Image.new("RGBA", size, (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.img)
        self.scale = scale

    def lift(self, region: tuple[int, int, int, int] | None = None) -> tuple[Image.Image, int, int] | None:
        area = region or (0, 0, self.img.width, self.img.height)
        part = self.img.crop(area) if region else self.img
        box = part.getchannel("A").getbbox()
        if box is None:
            return None
        x0, y0 = area[0] + box[0], area[1] + box[1]
        x1, y1 = area[0] + box[2], area[1] + box[3]
        # Snap to the output grid so scaled layers line up with the finished picture.
        s = self.scale
        ox, oy = math.floor(x0 * s), math.floor(y0 * s)
        ex, ey = math.ceil(x1 * s), math.ceil(y1 * s)
        src = (ox / s, oy / s, ex / s, ey / s)
        crop = self.img.crop((x0, y0, x1, y1))
        self.img.paste((0, 0, 0, 0), (x0, y0, x1, y1))
        if s == 1:
            return crop, x0, y0
        w, h = max(1, ex - ox), max(1, ey - oy)
        pad = Image.new("RGBA", (math.ceil(src[2] - src[0]) + 1, math.ceil(src[3] - src[1]) + 1), (0, 0, 0, 0))
        pad.paste(crop, (round(x0 - src[0]), round(y0 - src[1])))
        small = pad.resize((w, h), Image.Resampling.BILINEAR, box=(0, 0, src[2] - src[0], src[3] - src[1]))
        return small, ox, oy


class CardMotion:
    """One card's animation at `width` pixels wide."""

    def __init__(self, spec: dict[str, Any], shape: str = "story", width: int = 540) -> None:
        self.spec, self.shape = spec, shape
        full_w, full_h = C.SHAPES[shape]
        self.scale = width / full_w
        self.size = (width, round(full_h * self.scale))
        self.duration = card_ms(spec)
        self.settle = self.duration - HOLD_MS
        tone = C._TONES[spec["tone"]]
        self.bg = tone["bg"]

        still = C.render_card(spec, shape)
        self.still = still if still.size == self.size else still.resize(self.size, Image.Resampling.LANCZOS)

        self._pad = round(full_w * 0.08)
        deco = Image.new("RGBA", (full_w + 2 * self._pad, full_h + 2 * self._pad), (0, 0, 0, 0))
        C._draw_deco(ImageDraw.Draw(deco), C._deco_for(spec, shape), tone, full_w, full_h, self._pad)
        self.deco = deco.resize((round(deco.width * self.scale), round(deco.height * self.scale)),
                                Image.Resampling.BILINEAR)
        self._deco_pad = round(self._pad * self.scale)

        self.layers: list[_Layer] = []
        stage = _Stage((full_w, full_h), self.scale)
        self._build(stage, spec, shape)

    def _add(self, stage: _Stage, motion: str, start: float, dur: float) -> _Layer | None:
        lifted = stage.lift()
        if lifted is None:
            return None
        img, x, y = lifted
        layer = _Layer(img, x, y, motion, start, dur)
        self.layers.append(layer)
        return layer

    def _build(self, stage: _Stage, spec: dict[str, Any], shape: str) -> None:
        C._draw_header(stage.img, stage.draw, spec)
        self._add(stage, "fade", 120, 450)

        composer, layout = C._compose(stage.draw, spec, shape)
        y = C._content_top(layout)
        t = 260.0
        budget = 2300.0 if self.duration == CARD_MS else 3000.0
        planned: list[tuple[_Layer, float]] = []
        for block in composer.blocks:
            n = len(block.pieces)
            step = min(block.stagger, 1100 / max(1, n)) if n > 1 else 0
            longest = 0.0
            for i, piece in enumerate(block.pieces):
                piece.paint(y)
                motion = piece.motion
                dur = {"pop": 620, "drop": 520, "grow": 650, "slide": 520, "lead": 450}.get(motion, 560)
                offset = 0.0 if motion == "lead" else i * step + (120 if any(p.motion == "lead" for p in block.pieces) else 0)
                layer = self._add(stage, "rise" if motion == "lead" else motion, t + offset, dur)
                if layer is None:
                    continue
                if piece.recount is not None and spec.get("id") not in _NO_COUNT and _NUMBER.match(piece.value):
                    layer.count = self._counter(stage, piece, y, layer)
                planned.append((layer, layer.start))
                longest = max(longest, offset)
            t += 300 + min(longest, 700)
            y += block.height + block.gap

        # Squeeze a busy card's entrances so there is still time to read it.
        last = max((s for _, s in planned), default=0.0)
        if last > budget:
            k = (budget - 260) / (last - 260)
            for layer, s in planned:
                layer.start = 260 + (s - 260) * k

        C._draw_footer_squiggle(stage.draw, spec, shape)
        self._add(stage, "wipe", 500, 900)
        C._draw_footer_text(stage.draw, spec, shape)
        self._add(stage, "fade", 700, 500)

    def _counter(self, stage: _Stage, piece: C._Piece, y: int,
                 layer: _Layer) -> Callable[[float], tuple[Image.Image, int, int]]:
        recount = piece.recount
        assert recount is not None
        value = piece.value
        s = self.scale
        x0, y0 = int(layer.x / s), int(layer.y / s)
        y1 = min(stage.img.height, int((layer.y + layer.img.height) / s) + 40)
        region = (max(0, x0 - 40), max(0, y0 - 40), stage.img.width, y1)

        def draw(progress: float) -> tuple[Image.Image, int, int]:
            step = round(_clamp(progress) * 30)
            hit = layer.cache.get(step)
            if hit is not None:
                return hit
            recount(y, count_text(value, step / 30))
            lifted = stage.lift(region) or (layer.img, layer.x, layer.y)
            layer.cache[step] = lifted
            return lifted

        return draw

    def frame(self, ms: float, previous: Image.Image | None = None, direction: int = 1) -> Image.Image:
        """The card `ms` into its run. `previous` is wiped away by this card during the transition."""
        if ms >= self.settle:
            return self.still
        out = Image.new("RGB", self.size, self.bg)
        self._paint_deco(out, ms)
        for layer in self.layers:
            self._paint(out, layer, ms)
        blend_from = self.settle - _BLEND_MS
        if ms > blend_from:
            out = Image.blend(out, self.still, _in_out((ms - blend_from) / _BLEND_MS))
        if previous is not None and ms < TRANSITION_MS and previous.size == self.size:
            out = wipe(previous, out, ms / TRANSITION_MS, direction)
        return out

    def _paint_deco(self, out: Image.Image, ms: float) -> None:
        w = self.size[0]
        # Drift in from off to the side, sway gently, and come to rest where the picture has it.
        arrive = 1 - _out(ms / 1100)
        life = _clamp(ms / self.settle)
        sway = math.sin(life * math.pi * 2) * (1 - life)
        dx = (arrive * 0.07 + sway * 0.025) * w
        dy = (arrive * 0.04 - sway * 0.015) * w
        alpha = 0.35 + 0.65 * _out(ms / 700)
        img = _faded(self.deco, alpha)
        out.paste(img, (round(dx) - self._deco_pad, round(dy) - self._deco_pad), img)

    def _paint(self, out: Image.Image, layer: _Layer, ms: float) -> None:
        local = ms - layer.start
        if local <= 0:
            return
        p = _clamp(local / layer.dur)
        img, x, y = layer.img, layer.x, layer.y
        if layer.count is not None:
            c = _clamp(local / 1100)
            if c < 1:
                img, x, y = layer.count(_out(c))
        if p >= 1:
            out.paste(img, (x, y), img)
            return
        unit = self.size[0]
        e = _out(p)
        alpha = _clamp(p * 2.2)
        m = layer.motion
        if m == "rise":
            y += round((1 - e) * 0.06 * unit)
        elif m == "slide":
            x -= round((1 - e) * 0.12 * unit)
        elif m == "drop":
            y -= round((1 - _back(p)) * 0.09 * unit)
        elif m == "pop":
            k = 0.72 + 0.28 * _back(p)
            w, h = max(1, round(img.width * k)), max(1, round(img.height * k))
            y += (img.height - h) // 2
            img = img.resize((w, h), Image.Resampling.BILINEAR)
        elif m == "grow":
            h = max(1, round(img.height * e))
            y += img.height - h
            img = img.resize((img.width, h), Image.Resampling.BILINEAR)
            alpha = _clamp(p * 4)
        elif m == "wipe":
            img = img.crop((0, 0, max(1, round(img.width * _in_out(p))), img.height))
            alpha = 1.0
        elif m == "fade":
            alpha = e
        img = _faded(img, alpha)
        out.paste(img, (x, y), img)


def wipe(old: Image.Image, new: Image.Image, progress: float, direction: int = 1) -> Image.Image:
    """Slide `new` in over `old` behind a slanted edge."""
    w, h = new.size
    e = _in_out(progress)
    slant = w * 0.25
    edge = (w + slant) * (1 - e) - slant
    pts = [(edge + slant, 0), (w + slant, 0), (w + slant, h), (edge, h)]
    if direction < 0:
        pts = [(w - px, py) for px, py in pts]
    big = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(big).polygon([(px * 2, py * 2) for px, py in pts], fill=255)
    mask = big.reduce(2)
    shift = round((1 - e) * w * 0.08) * (1 if direction >= 0 else -1)
    moved = new if shift == 0 else Image.new("RGB", new.size)
    if shift:
        moved.paste(new, (shift, 0))
        if shift > 0:
            moved.paste(new.crop((0, 0, 1, h)).resize((shift, h)), (0, 0))
        else:
            moved.paste(new.crop((w - 1, 0, w, h)).resize((-shift, h)), (w + shift, 0))
    return Image.composite(moved, old, mask)
