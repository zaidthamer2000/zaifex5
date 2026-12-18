"""Picture editing used by Image Studio: crop, rotate/flip, resize, text or picture watermark."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..model import ConversionError, Options

MAX_PIXELS = 250_000_000
RATIOS = {"1:1": (1, 1), "4:3": (4, 3), "3:2": (3, 2), "16:9": (16, 9), "9:16": (9, 16), "3:4": (3, 4), "2:3": (2, 3)}


def has_edits(o: Options) -> bool:
    return bool(o.crop_spec.strip() or o.crop_ratio or o.rotate % 360 or o.flip or o.resize_mode != "none"
                or o.wm_text.strip() or o.wm_image)


def _crop(img: Image.Image, o: Options) -> Image.Image:
    w, h = img.size
    if o.crop_spec.strip():
        m = re.fullmatch(r"\s*(\d+)\s*[, ]\s*(\d+)\s*[, ]\s*(\d+)\s*[, ]\s*(\d+)\s*", o.crop_spec)
        if not m:
            raise ConversionError("Crop box must be four numbers: x, y, width, height (in pixels)")
        x, y, cw, ch = map(int, m.groups())
        if cw < 1 or ch < 1 or x + cw > w or y + ch > h:
            raise ConversionError(f"The crop box ({x},{y},{cw},{ch}) does not fit inside the {w}x{h} picture")
        return img.crop((x, y, x + cw, y + ch))
    if o.crop_ratio:
        if o.crop_ratio not in RATIOS:
            raise ConversionError(f"Unknown crop ratio: {o.crop_ratio}")
        rw, rh = RATIOS[o.crop_ratio]
        if w * rh > h * rw:                     # too wide: trim the sides
            nw, nh = round(h * rw / rh), h
        else:                                   # too tall: trim top and bottom
            nw, nh = w, round(w * rh / rw)
        x, y = (w - nw) // 2, (h - nh) // 2
        return img.crop((x, y, x + nw, y + nh))
    return img


def _rotate(img: Image.Image, o: Options) -> Image.Image:
    angle = o.rotate % 360
    if angle == 90:
        img = img.transpose(Image.ROTATE_270)           # clockwise
    elif angle == 180:
        img = img.transpose(Image.ROTATE_180)
    elif angle == 270:
        img = img.transpose(Image.ROTATE_90)
    elif angle:
        img = img.convert("RGBA").rotate(-angle, expand=True, resample=Image.BICUBIC)
    if "h" in o.flip:
        img = ImageOps.mirror(img)
    if "v" in o.flip:
        img = ImageOps.flip(img)
    return img


def target_size(w: int, h: int, o: Options) -> tuple[int, int]:
    """New (width, height) for the resize settings, keeping the aspect ratio when asked to."""
    if o.resize_mode == "percent":
        if not 1 <= o.resize_pct <= 1000:
            raise ConversionError("Percent must be between 1 and 1000")
        return max(1, round(w * o.resize_pct / 100)), max(1, round(h * o.resize_pct / 100))
    if o.resize_mode != "size":
        return w, h
    tw, th = int(o.resize_w), int(o.resize_h)
    if tw < 0 or th < 0 or tw > 40000 or th > 40000:
        raise ConversionError("Width and height must be between 1 and 40000 pixels")
    if tw == 0 and th == 0:
        raise ConversionError("Enter a width, a height, or both")
    if o.keep_aspect:
        if tw and th:                                     # fit inside the box
            scale = min(tw / w, th / h)
        else:
            scale = (tw / w) if tw else (th / h)
        return max(1, round(w * scale)), max(1, round(h * scale))
    return (tw or w), (th or h)


def _resize(img: Image.Image, o: Options, notes: list) -> Image.Image:
    nw, nh = target_size(*img.size, o)
    if (nw, nh) == img.size:
        return img
    if nw * nh > MAX_PIXELS:
        raise ConversionError("The resized picture would be too large for this computer's memory")
    if nw > img.width or nh > img.height:
        note = "Enlarging a picture makes it bigger but cannot add detail that was not there"
        if note not in notes:
            notes.append(note)
    return img.resize((nw, nh), Image.LANCZOS)


# -------------------------------------------------------------------------------- watermark
def _font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    from .docs import fonts
    files = fonts.register()["files"]
    return ImageFont.truetype(files["bold" if bold else "regular"], max(6, size))


def _paste_clipped(base: Image.Image, layer: Image.Image, x: int, y: int) -> None:
    """alpha-composite `layer` at (x, y) even when it sticks out of the picture."""
    W, H = base.size
    lx0, ly0 = max(0, -x), max(0, -y)
    lx1, ly1 = min(layer.width, W - x), min(layer.height, H - y)
    if lx1 <= lx0 or ly1 <= ly0:
        return
    base.alpha_composite(layer.crop((lx0, ly0, lx1, ly1)), (max(0, x), max(0, y)))


def watermark(img: Image.Image, o: Options) -> Image.Image:
    text = (o.wm_text or "").strip()
    if not text and not o.wm_image:
        return img
    from .pdftools import _slot, _prepare_image, _shaped
    if o.wm_position not in ("center", "tl", "tr", "bl", "br", "tile"):
        raise ConversionError(f"Unknown watermark position: {o.wm_position}")
    base = img.convert("RGBA")
    W, H = base.size
    opacity = max(0.03, min(1.0, o.wm_opacity / 100.0))
    span = W * (0.30 if o.wm_position == "tile" else max(5, min(100, o.wm_size)) / 100.0)
    layers: list[Image.Image] = []
    if text:
        shaped = _shaped(text)
        probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        width = probe.textlength(shaped, font=_font(20))
        fs = max(8, int(20 * span / max(1.0, width)))
        font = _font(fs)
        tw, th = int(probe.textlength(shaped, font=font)) + 8, int(fs * 1.5)
        tile = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        ImageDraw.Draw(tile).text((4, th * 0.12), shaped, font=font, fill=(122, 127, 138, int(255 * opacity)))
        layers.append(tile)
    if o.wm_image:
        mark, _ = _prepare_image(Path(o.wm_image), opacity)
        mw = max(8, int(span))
        layers.append(mark.resize((mw, max(1, round(mw * mark.height / mark.width))), Image.LANCZOS))
    for layer in layers:
        if o.wm_angle % 360:
            layer = layer.rotate(-o.wm_angle, expand=True, resample=Image.BICUBIC)
        lw, lh = layer.size
        if o.wm_position == "tile":
            gx, gy = int(lw * 1.4), int(lh * 2.2)
            for yi, y in enumerate(range(0, H + gy, gy)):
                for x in range(-(gx // 2) * (yi % 2), W + gx, gx):
                    _paste_clipped(base, layer, x, y)
        else:
            ox, oy_from_bottom = _slot(o.wm_position, W, H, lw, lh)
            _paste_clipped(base, layer, int(ox), int(H - oy_from_bottom - lh))
    return base


# ------------------------------------------------------------------------------------ pipeline
def apply_edits(img: Image.Image, o: Options, notes: Optional[list] = None) -> Image.Image:
    """crop -> rotate/flip -> resize -> watermark. Returns the picture unchanged when no edit is requested."""
    notes = notes if notes is not None else []
    if not has_edits(o):
        return img
    img = _crop(img, o)
    img = _rotate(img, o)
    img = _resize(img, o, notes)
    img = watermark(img, o)
    return img
