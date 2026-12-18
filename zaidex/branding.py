"""ZAIDEX identity: name, taglines, contact links, colours and the geometric logo / icon set.

Everything here is plain data plus tiny renderers, so the same shapes can be drawn with Pillow (to make the .ico /
.png assets and to test them) and with Qt (inside the window).
"""
from __future__ import annotations

import math
from typing import Optional

APP_NAME = "ZAIDEX"
TAGLINE = "ONE TOOL. EVERY FORMAT."
TAGLINE_2 = "DESIGNED FOR SPEED. BUILT BY AN ENGINEER."
DEVELOPER = "ZAID"
CREDIT = "ENGINEERED BY ZAID"
TELEGRAM_HANDLE, TELEGRAM_URL = "zaiod", "https://t.me/zaiod"
INSTAGRAM_HANDLE, INSTAGRAM_URL = "its_zai.d", "https://www.instagram.com/its_zai.d"

COLORS = {
    "bg": "#0B1020", "surface": "#11182A", "purple": "#8B5CF6", "blue": "#3B82F6", "cyan": "#22D3EE",
    "text": "#F8FAFC", "muted": "#94A3B8",
}
GRADIENT = (COLORS["purple"], COLORS["blue"], COLORS["cyan"])


# --------------------------------------------------------------------------------- logo
# 512 x 512 box. A rounded square (gradient) holding a "Z" whose two bars end in arrows:
# data goes in at the bottom-left, comes out at the top-right - a converter in one shape.
LOGO_BOX = 512
LOGO_SQUARE = (32, 32, 480, 480, 118)                   # x0, y0, x1, y1, corner radius
LOGO_Z = [
    [(120, 138), (336, 138), (402, 172), (336, 206), (120, 206)],     # top bar with the arrow tip
    [(336, 206), (268, 206), (176, 306), (244, 306)],                  # the diagonal
    [(392, 306), (176, 306), (110, 340), (176, 374), (392, 374)],     # bottom bar with the arrow tip
]


def _hex(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def gradient_at(t: float, stops=GRADIENT) -> tuple[int, int, int]:
    """Colour at position t (0..1) along the brand gradient purple -> blue -> cyan."""
    t = max(0.0, min(1.0, t))
    seg = t * (len(stops) - 1)
    i = min(int(seg), len(stops) - 2)
    f = seg - i
    a, b = _hex(stops[i]), _hex(stops[i + 1])
    return tuple(round(a[k] + (b[k] - a[k]) * f) for k in range(3))


def render_logo(size: int = 512, with_background: bool = True):
    """The logo as a Pillow RGBA image (4x supersampled for smooth edges)."""
    from PIL import Image, ImageDraw
    import numpy as np
    ss = 4
    big = size * ss
    k = big / LOGO_BOX
    canvas = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    x0, y0, x1, y1, r = LOGO_SQUARE
    if with_background:
        ys, xs = np.mgrid[0:big, 0:big]
        t = ((xs + ys) / (2.0 * big)).astype("float32")
        stops = np.array([_hex(c) for c in GRADIENT], dtype="float32")
        seg = np.clip(t, 0, 1) * (len(stops) - 1)
        idx = np.minimum(seg.astype(int), len(stops) - 2)
        frac = (seg - idx)[..., None]
        rgb = stops[idx] + (stops[idx + 1] - stops[idx]) * frac
        grad = Image.fromarray(np.dstack([rgb, np.full((big, big), 255, "float32")]).astype("uint8"), "RGBA")
        mask = Image.new("L", (big, big), 0)
        ImageDraw.Draw(mask).rounded_rectangle([x0 * k, y0 * k, x1 * k, y1 * k], radius=r * k, fill=255)
        canvas.paste(grad, (0, 0), mask)
    ink = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(ink)
    fill = _hex(COLORS["text"]) + (255,)
    for poly in LOGO_Z:
        d.polygon([(x * k, y * k) for x, y in poly], fill=fill)
    canvas.alpha_composite(ink)
    return canvas.resize((size, size), Image.LANCZOS)


def logo_svg() -> str:
    pts = lambda poly: " ".join(f"{x},{y}" for x, y in poly)
    x0, y0, x1, y1, r = LOGO_SQUARE
    stops = "".join(f'<stop offset="{i / 2:.1f}" stop-color="{c}"/>' for i, c in enumerate(GRADIENT))
    z = "".join(f'<polygon points="{pts(p)}" fill="{COLORS["text"]}"/>' for p in LOGO_Z)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">'
            f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">{stops}</linearGradient></defs>'
            f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" rx="{r}" fill="url(#g)"/>{z}</svg>')


# ---------------------------------------------------------------------------------- icons
# 24 x 24 grid, drawn as strokes. Primitives: line, poly (open/closed), rect (rounded), circle, dot.
def _gear() -> list:
    out = [("circle", 12, 12, 3.2), ("circle", 12, 12, 7.2)]
    for i in range(8):
        a = math.radians(i * 45)
        out.append(("line", 12 + 7.2 * math.cos(a), 12 + 7.2 * math.sin(a), 12 + 10 * math.cos(a), 12 + 10 * math.sin(a)))
    return out


ICONS: dict[str, list] = {
    "home": [("poly", [(3, 11), (12, 3), (21, 11)], False), ("poly", [(5, 10), (5, 20), (19, 20), (19, 10)], False),
             ("poly", [(10, 20), (10, 14), (14, 14), (14, 20)], False)],
    "documents": [("poly", [(6, 3), (14, 3), (19, 8), (19, 21), (6, 21)], True), ("poly", [(14, 3), (14, 8), (19, 8)], False),
                  ("line", 9, 13, 16, 13), ("line", 9, 17, 16, 17)],
    "pdf": [("poly", [(8, 6), (8, 3), (19, 3), (19, 16), (16, 16)], False), ("rect", 5, 6, 11, 15, 2),
            ("line", 8, 11, 13, 11), ("line", 8, 15, 13, 15)],
    "image": [("rect", 3, 4, 18, 16, 3), ("circle", 9, 10, 1.8), ("poly", [(3, 18), (9, 13), (13, 17), (16, 14), (21, 19)], False)],
    "audio": [("poly", [(9, 17), (9, 5), (19, 3), (19, 15)], False), ("circle", 7, 17, 2.4), ("circle", 17, 15, 2.4),
              ("line", 9, 9, 19, 7)],
    "video": [("rect", 3, 5, 13, 14, 3), ("poly", [(16, 10), (21, 7), (21, 17), (16, 14)], True)],
    "archive": [("rect", 3, 4, 18, 5, 1.5), ("poly", [(5, 9), (5, 20), (19, 20), (19, 9)], False), ("line", 10, 13, 14, 13)],
    "batch": [("poly", [(12, 3), (21, 8), (12, 13), (3, 8)], True), ("poly", [(3, 12), (12, 17), (21, 12)], False),
              ("poly", [(3, 16), (12, 21), (21, 16)], False)],
    "speech": [("rect", 9, 3, 6, 11, 3), ("poly", [(5, 11), (5, 12), (12, 18), (19, 12), (19, 11)], False),
               ("line", 12, 18, 12, 21), ("line", 9, 21, 15, 21)],
    "utilities": [("line", 4, 7, 20, 7), ("line", 4, 12, 20, 12), ("line", 4, 17, 20, 17), ("circle", 9, 7, 2),
                  ("circle", 15, 12, 2), ("circle", 8, 17, 2)],
    "history": [("circle", 12, 12, 9), ("poly", [(12, 7), (12, 12), (16, 14)], False)],
    "settings": _gear(),
    "about": [("circle", 12, 12, 9), ("line", 12, 11, 12, 17), ("line", 12, 7.6, 12, 7.7)],
    "drop": [("line", 12, 4, 12, 15), ("poly", [(7, 10), (12, 15), (17, 10)], False),
             ("poly", [(4, 17), (4, 20), (20, 20), (20, 17)], False)],
    "check": [("poly", [(5, 12.5), (10, 17), (19, 7)], False)],
    "cross": [("line", 6, 6, 18, 18), ("line", 18, 6, 6, 18)],
    "warning": [("poly", [(12, 4), (21, 20), (3, 20)], True), ("line", 12, 10, 12, 15), ("line", 12, 17.4, 12, 17.5)],
    "info": [("circle", 12, 12, 9), ("line", 12, 11, 12, 17), ("line", 12, 7.6, 12, 7.7)],
    "plus": [("line", 12, 5, 12, 19), ("line", 5, 12, 19, 12)],
    "folder": [("poly", [(3, 7), (3, 19), (21, 19), (21, 9), (11, 9), (9, 6), (3, 6)], False)],
    "telegram": [("poly", [(3, 11), (21, 4), (17, 20), (12, 15), (9, 19), (9, 14)], True), ("line", 9, 14, 21, 4)],
    "instagram": [("rect", 4, 4, 16, 16, 5), ("circle", 12, 12, 3.6), ("line", 17, 7, 17, 7.1)],
    "arrow": [("line", 5, 12, 19, 12), ("poly", [(13, 6), (19, 12), (13, 18)], False)],
    "film": [("rect", 3, 5, 18, 14, 2), ("line", 8, 5, 8, 19), ("line", 16, 5, 16, 19)],
    "scan": [("poly", [(4, 8), (4, 4), (8, 4)], False), ("poly", [(16, 4), (20, 4), (20, 8)], False),
             ("poly", [(20, 16), (20, 20), (16, 20)], False), ("poly", [(8, 20), (4, 20), (4, 16)], False),
             ("line", 4, 12, 20, 12)],
    "shrink": [("poly", [(4, 9), (9, 9), (9, 4)], False), ("poly", [(20, 15), (15, 15), (15, 20)], False),
               ("line", 9, 9, 3, 3), ("line", 15, 15, 21, 21)],
    "clean": [("poly", [(5, 19), (14, 6), (18, 9), (9, 21)], True), ("line", 15, 3, 15, 4), ("line", 20, 6, 21, 6)],
}
ICON_NAMES = tuple(ICONS)


def render_icon(name: str, size: int = 96, color: str = COLORS["text"], width: float = 1.9):
    """An icon as a Pillow RGBA image (supersampled) - used by the asset script and the tests."""
    from PIL import Image, ImageDraw
    ss = 6
    big = size * ss
    k = big / 24.0
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    col = _hex(color) + (255,)
    w = max(1, round(width * k))
    r = w / 2

    def dot(x, y):
        d.ellipse([x * k - r, y * k - r, x * k + r, y * k + r], fill=col)

    for prim in ICONS[name]:
        kind = prim[0]
        if kind == "line":
            _, x1, y1, x2, y2 = prim
            d.line([(x1 * k, y1 * k), (x2 * k, y2 * k)], fill=col, width=w)
            dot(x1, y1); dot(x2, y2)
        elif kind == "poly":
            _, pts, closed = prim
            seq = list(pts) + ([pts[0]] if closed else [])
            d.line([(x * k, y * k) for x, y in seq], fill=col, width=w, joint="curve")
            for x, y in seq:
                dot(x, y)
        elif kind == "rect":
            _, x, y, rw, rh, rr = prim
            d.rounded_rectangle([x * k, y * k, (x + rw) * k, (y + rh) * k], radius=rr * k, outline=col, width=w)
        elif kind == "circle":
            _, cx, cy, cr = prim
            d.ellipse([(cx - cr) * k, (cy - cr) * k, (cx + cr) * k, (cy + cr) * k], outline=col, width=w)
    return img.resize((size, size), Image.LANCZOS)
