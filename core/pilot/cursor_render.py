# Adapted from OpenUltron, Copyright 2026 Nitish. Apache-2.0. See LICENSE and NOTICE.
# M.O.N.D.A.Y. changes: quiet companion marker, fixed-size targets and eased motion.
"""Pilot feedback drawn beside the native Windows pointer."""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

GOLD = (239, 196, 125)
INK = (24, 25, 28)
CLICK_S = 0.28
BOX = (200, 112)
TIP = (BOX[0] // 2, BOX[1] // 2)


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def flight(p0, p1, t: float):
    """Glide directly to the target with zero speed at both ends."""
    e = ease(t)
    return p0[0] + (p1[0] - p0[0]) * e, p0[1] + (p1[1] - p0[1]) * e


def feedback(cursor, position, now, scale):
    """Visual changes only. Never move the click point or chase a moving mouse."""
    state = cursor["state"]
    if state in {"done", "stopped", "error"} and now >= cursor["linger"]:
        state = "idle"
    symbol = state if state in {"done", "error", "stopped", "confirm"} else "pilot"
    ripple = -1.0
    outline = None
    if math.dist(position, (cursor["x"], cursor["y"])) <= 2 * scale:
        elapsed = now - cursor["click_t"]
        if state in {"click", "done"} and cursor["click_t"] and 0 <= elapsed < CLICK_S:
            ripple = elapsed / CLICK_S
        # A point-only command leaves its named control visible for a moment.
        # Never frame the contents of a new page after a click.
        if state == "done" and cursor["target"]:
            left, top, right, bottom = cursor["target"]
            half_w = (right - left) / 2 + 3 * scale
            half_h = (bottom - top) / 2 + 3 * scale
            if half_w < TIP[0] * scale and half_h < TIP[1] * scale:
                fade = ease(min(now - cursor["target_t"], cursor["linger"] - now) / .2)
                outline = (half_w, half_h, round(112 * fade))
    return symbol, ripple, outline


def render(scale, symbol="pilot", ripple=-1.0, outline=None):
    """Render a transparent frame. Windows draws its own pointer above the marker."""
    # Oversample once when the artwork changes. Most pointer motion reuses
    # the same tiny bitmap, including the entire idle and thinking states.
    aa = 3
    size = tuple(round(n * scale) for n in BOX)
    img = Image.new("RGBA", (size[0] * aa, size[1] * aa))
    d = ImageDraw.Draw(img)
    k = scale * aa
    x, y = (round(v * scale) * aa for v in TIP)
    if outline:
        half_w, half_h, opacity = outline
        w, h = half_w * aa, half_h * aa
        d.rounded_rectangle((x - w, y - h, x + w, y + h), radius=min(w, h, 6 * k),
                            outline=(*GOLD, opacity), width=round(k))

    if 0 <= ripple <= 1:
        radius = (5 + 10 * ease(ripple)) * k
        opacity = round(110 * math.sin(math.pi * ripple) ** 2)
        d.ellipse((x - radius, y - radius, x + radius, y + radius),
                  outline=(*GOLD, opacity), width=round(1.4 * k))

    # Keep the badge clear of the hotspot and the standard arrow or text caret.
    cx, cy = x + 18 * k, y + 21 * k
    r = 7.5 * k
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*INK, 239),
              outline=(146, 131, 107, 224), width=round(.8 * k))

    def point(dx, dy):
        return cx + dx * k, cy + dy * k

    if symbol == "done":
        d.line([point(-3.5, 0), point(-1, 2.4), point(3.8, -2.7)],
               fill=GOLD, width=round(1.6 * k), joint="curve")
    elif symbol in {"error", "confirm"}:
        color = (246, 163, 143) if symbol == "error" else GOLD
        d.rounded_rectangle((*point(-.8, -3.7), *point(.8, .9)), radius=k, fill=color)
        d.ellipse((*point(-1, 2), *point(1, 4)), fill=color)
    elif symbol == "stopped":
        d.rounded_rectangle((*point(-2.7, -2.7), *point(2.7, 2.7)), radius=k, fill=(196, 194, 188))
    else:
        # Four tapered points, with the same warm highlight as the desktop UI.
        d.polygon([point(dx, dy) for dx, dy in (
            (0, -5), (1, -2), (2, -1), (4.6, 0), (2, 1), (1, 2),
            (0, 5), (-1, 2), (-2, 1), (-4.6, 0), (-2, -1), (-1, -2),
        )], fill=GOLD)
    return img.resize(size, Image.Resampling.LANCZOS)
