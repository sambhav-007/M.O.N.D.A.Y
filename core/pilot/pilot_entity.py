"""Transparent, top-centre Presence view for the click-through Windows overlay."""
from __future__ import annotations

from functools import lru_cache
import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

FRAME_SIZE = 192
FPS = 24
W, H = 328, 194
ORB = 156


def _cloud():
    """A small 3D particle field for startup, non-WebGL clients and lost frames."""
    rng = np.random.default_rng(17)
    points = rng.normal(size=(440, 3))
    points /= np.linalg.norm(points, axis=1)[:, None]
    points *= .3 + .7 * rng.random((len(points), 1)) ** .7
    subset = points[:96]
    dist = np.linalg.norm(subset[:, None] - subset, axis=2)
    edges = np.argwhere(np.triu(dist < .46, k=1))
    return points, edges


_POINTS, _EDGES = _cloud()


def _native_frame(status, now):
    listening = status.startswith(("Listening", "Confirm"))
    speaking = status.startswith("Speaking")
    speed, pulse, size = ((.65, 14, 1.42) if speaking else
                          (.35, 6, .78) if listening else (.12, 1.8, 1))
    angle = now * speed
    s, c = math.sin(angle), math.cos(angle)
    xyz = _POINTS @ np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    xyz *= 2.4 * (size + .08 * math.sin(now * pulse))
    f = FRAME_SIZE / 2
    distance = 7.2 + 2.3 * size
    xy = f + xyz[:, :2] * (f / math.tan(math.pi / 8)) / (distance - xyz[:, 2:3])
    coords = list(map(tuple, xy))
    image = Image.new("RGB", (FRAME_SIZE, FRAME_SIZE))
    draw = ImageDraw.Draw(image)
    for a, b in _EDGES[:142]:
        draw.line((coords[a], coords[b]), fill=(72, 123, 96))
    for i, (x, y) in enumerate(coords):
        color = ((255, 103, 0), (255, 143, 0), (255, 215, 0), (0, 243, 255))[i % 4]
        if i % 3:
            draw.point((x, y), fill=color)
        else:
            draw.rectangle((x, y, x + 1, y + 1), fill=color)
    return image


def _label(status, step):
    main, _, detail = status.partition(" · ")
    if main == "Choose":
        return "WHICH ONE?", detail, "#83ece6"
    if main == "Confirm":
        return "CONFIRM   YES / NO", detail, "#ffca77"
    if main == "Working":
        return "WORKING", (f"{step:02d}   " if step else "") + detail, "#ffbb64"
    if main == "Listening":
        return "LISTENING", detail, "#83ece6"
    if main == "Speaking":
        return "SPEAKING", "", "#abd6ff"
    return main.upper(), detail, "#e5e7ec"


def _font(name, size):
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default(size=size)


@lru_cache(maxsize=24)
def _caption(status, step, scale):
    """Small outlined type stays legible on both light and dark applications."""
    title, detail, color = _label(status, step)
    k = scale * 2
    layer = Image.new("RGBA", (round(W * k), round(42 * k)))
    draw = ImageDraw.Draw(layer)
    for text, y, font, ink in [
        (title, 10, _font("consolab.ttf", round(13 * k)), color),
        (detail, 27, _font("segoeui.ttf", round(11.5 * k)), "#f5f7fb"),
    ]:
        if not text:
            continue
        while len(text) > 1 and draw.textlength(text, font=font) > (W - 16) * k:
            text = text[:-2] + "…"
        draw.text((layer.width / 2, y * k), text, font=font, anchor="mm", fill=ink,
                  stroke_width=max(1, round(1.6 * k)), stroke_fill=(5, 8, 13, 235))
    return layer.resize((round(W * scale), round(42 * scale)), Image.Resampling.LANCZOS)


def render(status, step, now, scale, frame=None):
    """Composite only the scene and a status caption, never a rectangular background."""
    if frame is not None and 0 <= now - frame[0] < .65:
        # WebGL returns scanlines from the lower left with additive RGB on black.
        rgb = Image.frombytes("RGBA", (FRAME_SIZE, FRAME_SIZE), frame[1], "raw", "RGBA", 0, -1).convert("RGB")
    else:
        rgb = _native_frame(status, now)
    # Keep the label near the cloud as it contracts to listen and expands to speak.
    # Use the extent before bloom so the glow does not move the text.
    bounds = rgb.getbbox()
    bottom = bounds[3] * ORB / FRAME_SIZE if bounds else ORB
    inset = min(16, max(0, round((ORB - bottom) * .55)))
    glow = rgb.filter(ImageFilter.GaussianBlur(2.1))
    rgb = ImageChops.add(rgb, glow)
    r, g, b = rgb.split()
    light = ImageChops.lighter(ImageChops.lighter(r, g), b)
    alpha = ImageChops.add(light, light.filter(ImageFilter.GaussianBlur(5)))
    rgb.putalpha(alpha)
    side = round(ORB * scale)
    orb = rgb.resize((side, side), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (round(W * scale), round(H * scale)))
    out.paste(orb, ((out.width - side) // 2, -round(inset * scale)))
    out.alpha_composite(_caption(status, step, scale), (0, round((152 - 2 * inset) * scale)))
    return out
