#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""GozVI brand kit builder.

One source of truth for the whole identity kit: the pixel geometry, the palette,
the gradient stops, every raster asset, the vector wordmark, the token files and
the HTML deliverables.

Usage
-----
    python build_brand.py                  # write everything into this folder
    python build_brand.py --out <folder>    # stage a copy somewhere else
    python build_brand.py --skip-sheet      # rasters + vectors + tokens only
    python build_brand.py --check           # list what was written

Everything is drawn on an integer cell grid so it stays crisp at every size.
The VI is an original pixel rendering; nothing is traced from any game logo.
"""

import argparse
import json
import math
import os
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# --------------------------------------------------------------------------- tokens

BG = "#07060A"
PANEL = "#0C0B11"
PANEL2 = "#11101A"
INK = "#F3F1F7"
DIM = "#8D8798"
DIM2 = "#615C6D"
AMBER = "#FFA83E"
PINK = "#FF3E8C"
VIOLET = "#7638E8"

PALETTE = {"bg": BG, "panel": PANEL, "panel-2": PANEL2, "ink": INK,
           "dim": DIM, "dim-2": DIM2, "amber": AMBER, "pink": PINK, "violet": VIOLET}

BRAND_STOPS = [(0.0, AMBER), (0.52, PINK), (1.0, VIOLET)]
BRAND_ANGLE = 135

RADII = {"xs": 4, "sm": 6, "md": 8, "lg": 12, "xl": 16, "2xl": 24, "pill": 999}
SPACE = {"1": 4, "2": 8, "3": 12, "4": 16, "5": 24, "6": 32, "7": 48, "8": 64, "9": 96, "10": 128}

TYPE_SCALE = [
    ("display", 96, 1.02, 700, "-0.02em"),
    ("h1", 64, 1.06, 700, "-0.02em"),
    ("h2", 40, 1.12, 600, "-0.01em"),
    ("h3", 28, 1.2, 600, "-0.01em"),
    ("body-lg", 20, 1.55, 400, "0"),
    ("body", 16, 1.6, 400, "0"),
    ("small", 14, 1.5, 400, "0"),
    ("label", 12, 1.4, 600, "0.14em"),
]

FONTS = {
    "display": '"Bahnschrift", "Segoe UI Variable Display", "Segoe UI", system-ui, sans-serif',
    "text": '"Bahnschrift", "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif',
    "mono": '"Cascadia Mono", "Consolas", ui-monospace, "SF Mono", monospace',
}

SHADOWS = {
    "glow-pink": "0 0 24px rgba(255,62,140,.35), 0 0 64px rgba(255,62,140,.16)",
    "glow-violet": "0 0 28px rgba(118,56,232,.34), 0 0 80px rgba(118,56,232,.16)",
    "glow-amber": "0 0 20px rgba(255,168,62,.30)",
    "panel": "0 24px 80px rgba(0,0,0,.55)",
    "hairline-inset": "inset 0 1px 0 rgba(255,255,255,.06)",
}

# --------------------------------------------------------------------------- geometry
# "GOZ": three capitals on the same cell grid, cap line and cut rhythm as the
# "Cyber" table this replaces: seven rows on cap row 0 and baseline row 6, two-cell
# verticals, one-row horizontals, one-cell 45-degree corner cuts, sheared 11.3
# degrees by the continuous pixel shear below. Re-cut for three caps rather than
# letter-substituted, and byte-identical to the GOZ grid the launcher re-derived
# (cross-seam, one mark). A seven-wide cut with three-cell counters was drawn and
# rendered beside it; it gained a little at 32 px and lost the original's
# one-row horizontals, so the six-wide cut shipped.
#
# Spacing is re-derived for three dense capitals. One cell of sidebearing per
# pair (GOZ_GAPS) keeps the white run identical at every stem, since all three
# forms are straight-sided; the Z's full-height right bar means the word-to-VI
# air is two cells (VI_GAP) rather than the five-glyph mark's three, which read
# as a gap instead of a rhythm once the word lost two letters.
GOZ_GLYPHS = {
    "G": (0, 6, ["011110",
                 "110011",
                 "110000",
                 "110011",
                 "110111",
                 "110011",
                 "011110"]),
    "O": (0, 6, ["011110",
                 "110011",
                 "110011",
                 "110011",
                 "110011",
                 "110011",
                 "011110"]),
    "Z": (0, 6, ["111111",
                 "000011",
                 "000110",
                 "001100",
                 "011000",
                 "110000",
                 "111111"]),
}
GOZ_GAPS = (1, 1)
BASELINE_ROW = 6
SHEAR_SLOPE = 0.20          # tan(11.3 deg): the italic lean
SHEAR_DEG = 11.3

# "VI": 9 rows, set heavier than the word so it anchors the lockup.
def _v_rows():
    """Heavy V: 3-cell legs on a 13-cell grid, stepping in one cell every two rows,
    closed with a flat two-cell foot instead of a point."""
    rows = []
    for r in range(9):
        row = ["0"] * 13
        left = r // 2
        for c in range(left, left + 3):
            row[c] = "1"
        for c in range(10 - left, 13 - left):
            row[c] = "1"
        if r >= 6:                      # close the vertex: no slot, flat foot
            for c in range(left, 13 - left):
                row[c] = "1"
        rows.append("".join(row))
    return rows


V_ROWS = _v_rows()
VI_ROWS = 9                 # V height in cells
I_TOP = 0                   # level with the V: one shared cap line
I_BOTTOM = 8
I_X = 15                    # 3-cell stem, two cells of air after the V

VI_SHIFT = -2
VI_GAP = 2
I_STEM = 3

# Micro mark: 12 x 8 cells, drawn at 64 px and below where the 9-row VI stops reading.
MICRO_V = ["1100011",
           "1100011",
           "1100011",
           "0110110",
           "0110110",
           "0011100",
           "0011100",
           "0011100"]
MICRO_W, MICRO_H = 13, 8

FONT_DIR = os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts")

# --------------------------------------------------------------------------- colour helpers


def hx(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def ramp(stops, t):
    t = max(0.0, min(1.0, t))
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        if p0 <= t <= p1:
            k = 0.0 if p1 == p0 else (t - p0) / (p1 - p0)
            a, b = hx(c0), hx(c1)
            return tuple(int(round(a[j] + (b[j] - a[j]) * k)) for j in range(3))
    return hx(stops[-1][1])


def grad_rgb(size, bbox, stops, angle=BRAND_ANGLE):
    """CSS-style linear gradient: 0deg points up, angles run clockwise."""
    W, H = size
    x0, y0, x1, y1 = bbox
    a = math.radians(angle)
    dx, dy = math.sin(a), -math.cos(a)
    xs = np.arange(W, dtype=np.float64)[None, :]
    ys = np.arange(H, dtype=np.float64)[:, None]
    proj = xs * dx + ys * dy
    p0 = x0 * dx + y0 * dy
    p1 = x1 * dx + y1 * dy
    if abs(p1 - p0) < 1e-9:
        t = np.zeros((H, W))
    else:
        t = np.clip((proj - p0) / (p1 - p0), 0.0, 1.0)
    pos = [s[0] for s in stops]
    out = np.zeros((H, W, 3), dtype=np.uint8)
    for j in range(3):
        vals = [hx(s[1])[j] for s in stops]
        out[:, :, j] = np.interp(t, pos, vals).astype(np.uint8)
    return Image.fromarray(out, "RGB")


def glyph_mask(cells, u, ox, oy, size):
    W, H = size
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    for c, r in cells:
        x, y = ox + c * u, oy + r * u
        d.rectangle([x, y, x + u - 1, y + u - 1], fill=255)
    return m


def shear_italic(mask, slope, baseline_y):
    """Continuous pixel shear: rows above the baseline lean to the right."""
    return mask.transform(mask.size, Image.AFFINE,
                          (1, slope, -slope * baseline_y, 0, 1, 0),
                          resample=Image.NEAREST)


def shift_l(mask, dx=0, dy=0):
    out = Image.new("L", mask.size, 0)
    out.paste(mask, (dx, dy))
    return out


def tint(mask, colour, alpha=1.0, blur=0.0, dx=0, dy=0):
    m = mask
    if blur:
        m = m.filter(ImageFilter.GaussianBlur(blur))
    if dx or dy:
        m = shift_l(m, dx, dy)
    layer = Image.new("RGBA", m.size, hx(colour) + (255,))
    return Image.composite(layer, Image.new("RGBA", m.size, (0, 0, 0, 0)),
                           m.point(lambda v: int(v * alpha)))


def fill_grad(mask, size, bbox, stops, angle=BRAND_ANGLE):
    g = grad_rgb(size, bbox, stops, angle).convert("RGBA")
    return Image.composite(g, Image.new("RGBA", size, (0, 0, 0, 0)), mask)


def radial(size, centre, radius, colour, alpha, blur=None):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).ellipse([centre[0] - radius, centre[1] - radius,
                               centre[0] + radius, centre[1] + radius], fill=255)
    m = m.filter(ImageFilter.GaussianBlur(blur if blur is not None else radius * 0.85))
    return tint(m, colour, alpha)


def add_grid(img, step, alpha=9):
    W, H = img.size
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for x in range(0, W, step):
        d.line([(x, 0), (x, H)], fill=(255, 255, 255, alpha))
    for y in range(0, H, step):
        d.line([(0, y), (W, y)], fill=(255, 255, 255, alpha))
    return Image.alpha_composite(img, ov)


def add_scanlines(img, step, alpha=10):
    W, H = img.size
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for y in range(0, H, step):
        d.line([(0, y), (W, y)], fill=(0, 0, 0, alpha))
    return Image.alpha_composite(img, ov)


def add_grain(img, amount=2.4, seed=7):
    a = np.asarray(img.convert("RGB"), dtype=np.int16)
    rng = np.random.default_rng(seed)
    a = np.clip(a + rng.normal(0, amount, (a.shape[0], a.shape[1], 1)), 0, 255).astype(np.uint8)
    out = Image.fromarray(a, "RGB").convert("RGBA")
    out.putalpha(img.getchannel("A"))
    return out


# --------------------------------------------------------------------------- text


def font(name, size, weight=None):
    f = ImageFont.truetype(os.path.join(FONT_DIR, name), size)
    if weight:
        try:
            f.set_variation_by_name(weight)
        except Exception:
            pass
    return f


def text_width(d, text, f, tracking=0):
    if not text:
        return 0
    return sum(d.textlength(ch, font=f) for ch in text) + tracking * (len(text) - 1)


def draw_tracked(d, xy, text, f, fill, tracking=0):
    x, y = xy
    for ch in text:
        d.text((x, y), ch, font=f, fill=fill)
        x += d.textlength(ch, font=f) + tracking


def draw_tracked_center(d, cx, y, text, f, fill, tracking=0):
    w = text_width(d, text, f, tracking)
    draw_tracked(d, (cx - w / 2, y), text, f, fill, tracking)


# --------------------------------------------------------------------------- cells


def goz_cells():
    cells, x = [], 0
    for i, ch in enumerate("GOZ"):
        top, w, rows = GOZ_GLYPHS[ch]
        for r, row in enumerate(rows):
            for c, bit in enumerate(row):
                if bit == "1":
                    cells.append((x + c, top + r))
        x += w + (GOZ_GAPS[i] if i < len(GOZ_GAPS) else 1)
    return cells, max(c for c, _ in cells)


def vi_cells():
    """VI monogram: pixel V plus a taller stem with 45-degree bevels, no serifs.

    The bevels are the same 45 degrees the V's legs step at, so the two forms are
    cut from one rhythm; the I never grows a slab or a foot.
    """
    cells = []
    for r, row in enumerate(V_ROWS):
        for c, bit in enumerate(row):
            if bit == "1":
                cells.append((c, r))
    for r in range(I_TOP, I_BOTTOM + 1):
        for c in range(I_X, I_X + 3):
            if r == I_TOP and c == I_X:          # top bevel
                continue
            if r == I_BOTTOM and c == I_X + 2:   # bottom bevel
                continue
            cells.append((c, r))
    return cells, I_X + 3


def micro_cells():
    """12 x 8 micro mark: the V at two cells of stroke, the I as a bevelled bar."""
    cells = []
    for r, row in enumerate(MICRO_V):
        for c, bit in enumerate(row):
            if bit == "1":
                cells.append((c, r))
    for r in range(MICRO_H):
        for t in range(2):
            if r == 0 and t == 1:          # top bevel
                continue
            if r == MICRO_H - 1 and t == 0:  # bottom bevel
                continue
            cells.append((10 + t, r))
    return cells


GOZ, GOZ_W = goz_cells()
VI, VI_W = vi_cells()
MICRO = micro_cells()


def lockup_cells(stacked=False):
    if not stacked:
        cy = list(GOZ)
        vx = GOZ_W + VI_GAP
        vi = [(c + vx, r + VI_SHIFT) for c, r in VI]
        top = min(min(r for c, r in vi), min(r for c, r in cy))
        return cy, vi, (0, top, vx + VI_W - 1, 8)
    span = max(GOZ_W, VI_W)
    ci = (span - GOZ_W) // 2
    cy = [(c + ci, r) for c, r in GOZ]
    vx = (span - VI_W) // 2
    vi = [(c + vx, r + 10) for c, r in VI]
    return cy, vi, (0, 0, span - 1, 18)


# --------------------------------------------------------------------------- raster lockup


def tear(canvas, plate_bg, u, oy, cap_h, strength=1.0, x1=None, phase=0.0):
    """Two fixed scan tears: a hairline band cut and displaced a few pixels.

    The band is cleared back to the plate before the shifted copy lands, so the
    slice reads as a clean displacement instead of a hole punched in a glyph.
    Deterministic positions, so every plate carries the same signature.
    """
    W, H = canvas.size
    x1 = W if x1 is None else min(W, x1)
    for k, (frac, sign) in enumerate(((0.56, 1), (0.84, -1))):
        drift = math.sin(phase * 2 * math.pi + k * 2.1) * u * 0.35 if phase else 0.0
        h = max(2, int(round(u * 0.16 * strength)))
        y = int(oy + cap_h * frac + drift)
        dx = sign * max(3, int(round(u * 0.12 * strength)))
        strip = canvas.crop((0, y, x1, min(H, y + h)))
        canvas.paste(plate_bg.crop((0, y, x1, min(H, y + h))), (0, y))
        canvas.paste(strip, (dx, y), strip)
    return canvas


def dark_plate(size, grain=False):
    W, H = size
    plate = grad_rgb(size, (0, 0, W, H), [(0.0, PANEL), (1.0, BG)], 90).convert("RGBA")
    plate = Image.alpha_composite(plate, radial(size, (W * 0.68, H * 0.34), int(W * 0.30), VIOLET, 0.28))
    plate = Image.alpha_composite(plate, radial(size, (W * 0.5, H * 1.15), int(W * 0.42), PINK, 0.10))
    return add_grain(plate, 1.6) if grain else plate


def render_lockup(u=32, mode="full", bg="dark", stacked=False, pad=2, glitch=True,
                  seed=11, strength=1.0, bg_img=None, phase=0.0):
    """mode: full | white | black | light.   bg: dark | light | None."""
    rnd = random.Random(seed)
    cy, vi, (x0, y0c, x1, y1c) = lockup_cells(stacked)
    gw, gh = x1 - x0 + 1, y1c - y0c + 1
    W, H = (gw + pad * 2) * u, (gh + pad * 2) * u
    ox, oy = (pad - x0) * u, (pad - y0c) * u

    flat_ink = mode in ("white", "black")
    if mode == "black":
        ink_stops = [(0.0, "#000000"), (1.0, "#000000")]
    elif mode == "light":
        ink_stops = [(0.0, "#17131F"), (1.0, "#2E2739")]
    else:
        ink_stops = [(0.0, "#FFFFFF"), (1.0, "#DDE4FF")]

    if bg_img is not None:
        canvas = bg_img.copy()
    elif bg == "dark":
        canvas = dark_plate((W, H))
    elif bg == "light":
        canvas = grad_rgb((W, H), (0, 0, W, H), [(0.0, "#FBFAFD"), (1.0, "#EFEBF6")], 90).convert("RGBA")
    else:
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    plate_bg = canvas.copy()

    m_goz = shear_italic(glyph_mask(cy, u, ox, oy, (W, H)), SHEAR_SLOPE, oy + BASELINE_ROW * u)
    m_vi = glyph_mask(vi, u, ox, oy, (W, H))

    if bg in ("dark", "light") and not flat_ink:
        union = Image.new("L", (W, H), 0)
        union.paste(m_goz, (0, 0))
        union.paste(m_vi, (0, 0))
        halo = union.filter(ImageFilter.GaussianBlur(u * 0.9)).point(lambda v: int(v * 0.5))
        canvas = Image.alpha_composite(canvas, tint(halo, PINK, 0.26))

    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    use_glitch = glitch and not flat_ink and u >= 12
    if use_glitch:
        off = max(2, int(round(u * 0.09 * strength)))
        layer = Image.alpha_composite(layer, tint(m_goz, AMBER, 0.55, dx=-off))
        layer = Image.alpha_composite(layer, tint(m_goz, VIOLET, 0.55, dx=off))
    layer = Image.alpha_composite(layer, fill_grad(m_goz, (W, H), (0, oy, W, oy + 7 * u), ink_stops, 90))
    canvas = Image.alpha_composite(canvas, layer)

    if flat_ink:
        canvas = Image.alpha_composite(canvas, tint(m_vi, ink_stops[0][1], 1.0))
    else:
        if use_glitch:
            off = max(2, int(round(u * 0.10 * strength)))
            canvas = Image.alpha_composite(canvas, tint(m_vi, AMBER, 0.35, dx=-off))
            canvas = Image.alpha_composite(canvas, tint(m_vi, VIOLET, 0.35, dx=off))
        vy0 = oy + (VI_SHIFT if not stacked else 10) * u
        vx0 = ox + min(c for c, r in vi) * u
        vx1 = ox + (max(c for c, r in vi) + 1) * u
        canvas = Image.alpha_composite(
            canvas, fill_grad(m_vi, (W, H), (vx0, vy0, vx1, vy0 + 9 * u), BRAND_STOPS))

    if use_glitch and bg in ("dark", "light"):
        canvas = tear(canvas, plate_bg, u, oy, 7 * u, strength, ox + (GOZ_W + 1) * u, phase)

    if bg == "dark":
        canvas = add_scanlines(canvas, max(3, u // 5), 8)
    return canvas


# --------------------------------------------------------------------------- mark + icons


def rounded_mask(size, radius):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255)
    return m


def tile(size, grain=False):
    W, H = size
    base = grad_rgb(size, (0, 0, W, H), [(0.0, PANEL2), (0.35, PANEL), (1.0, BG)], 160).convert("RGBA")
    base = Image.alpha_composite(base, radial(size, (W * 0.3, H * 0.12), int(W * 0.8), VIOLET, 0.20))
    base = Image.alpha_composite(base, radial(size, (W * 0.85, H * 0.95), int(W * 0.7), PINK, 0.10))
    return add_grain(base, 1.4) if grain else base


def render_mark(size):
    """VI on a dark plate: pixel VI from 128 px up, the micro mark below."""
    W = H = size
    plate = tile((W, H))
    if size >= 128:
        u = max(2, int(round(size * 0.70 / VI_W)))
        ox, oy = (W - VI_W * u) // 2, (H - 9 * u) // 2
        m = glyph_mask(VI, u, ox, oy, (W, H))
        plate = Image.alpha_composite(plate, tint(m.filter(ImageFilter.GaussianBlur(u * 0.7)), PINK, 0.30))
        plate = Image.alpha_composite(plate, fill_grad(m, (W, H), (ox, oy, ox + VI_W * u, oy + 9 * u), BRAND_STOPS))
        plate = add_scanlines(plate, max(3, u // 5), 8)
    elif size <= 24:
        # 16 and 24 px are drawn at native resolution: a 1 px gap survives only
        # when it stays a hard pixel instead of getting antialiased into mush.
        u = 1
        ox, oy = (W - MICRO_W * u) // 2, (H - MICRO_H * u) // 2
        m = glyph_mask(MICRO, u, ox, oy, (W, H))
        plate = Image.alpha_composite(plate, fill_grad(
            m, (W, H), (ox, oy, ox + MICRO_W * u, oy + MICRO_H * u), BRAND_STOPS))
    else:
        ss = 3
        big = (W * ss, H * ss)
        u = max(2, int(round(big[0] * 0.70 / MICRO_W)))
        ox, oy = (big[0] - MICRO_W * u) // 2, (big[1] - MICRO_H * u) // 2
        m = glyph_mask(MICRO, u, ox, oy, big)
        layer = fill_grad(m, big, (ox, oy, ox + MICRO_W * u, oy + MICRO_H * u), BRAND_STOPS)
        plate = plate.resize(big, Image.LANCZOS)
        plate = Image.alpha_composite(plate, layer)
        plate = plate.resize((W, H), Image.LANCZOS)
    return plate


def render_icon(size, radius_pct=0.18):
    img = render_mark(size)
    r = max(2, int(round(size * radius_pct)))
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(img, (0, 0), rounded_mask((size, size), r))
    return out


def render_legibility_strip():
    """Native-size proof: micro mark at 16/24/32/48 px on dark and on light."""
    W, H = 720, 300
    img = grad_rgb((W, H), (0, 0, W, H), [(0.0, PANEL), (1.0, BG)], 90).convert("RGBA")
    img = Image.alpha_composite(img, radial((W, H), (W * 0.5, H * 0.1), int(W * 0.5), VIOLET, 0.18))
    d = ImageDraw.Draw(img)
    lab = font("CascadiaMono.ttf", 11)

    img.alpha_composite(Image.new("RGBA", (250, 110), (246, 243, 250, 255)), (420, 100))
    for i, s in enumerate((16, 24, 32, 48)):
        x = 60 + i * 88
        img.alpha_composite(render_mark(s), (x, 100))
        draw_tracked_center(d, x + s / 2, 100 + s + 12, f"{s}", lab, hx(DIM2), 0.6)
        if s <= 32:
            img.alpha_composite(render_mark(s), (452 + i * 46, 140))

    draw_tracked(d, (60, 44), "MICRO MARK AT NATIVE SIZE", lab, hx(AMBER), 2.2)
    draw_tracked(d, (60, 66), "16 / 24 / 32 / 48 px on dark", lab, hx(DIM2), 1.1)
    draw_tracked(d, (424, 226), "16 / 24 / 32 px on a light plate", lab, hx(DIM2), 1.1)
    return img.convert("RGB")


# --------------------------------------------------------------------------- social


def render_banner(W=1500, H=500):
    img = grad_rgb((W, H), (0, 0, W, H), [(0.0, "#0A0810"), (0.55, BG), (1.0, "#08060C")], 90).convert("RGBA")
    img = Image.alpha_composite(img, radial((W, H), (W * 0.55, H * 0.12), int(W * 0.40), VIOLET, 0.26))
    img = Image.alpha_composite(img, radial((W, H), (W * 0.28, H * 1.05), int(W * 0.40), PINK, 0.12))
    img = add_grid(img, 84, 6)
    img = add_grain(img, 1.8)

    right_w, margin = 336, 84
    divider_x = W - margin - right_w - 40
    cells = (GOZ_W + VI_GAP + VI_W) + 2
    u = max(8, (divider_x - margin - 44) // cells)
    lock = render_lockup(u=u, bg=None, pad=1)
    lw, lh = lock.size
    img.alpha_composite(lock, (margin, (H - lh) // 2))

    d = ImageDraw.Draw(img)
    d.line([(divider_x, 96), (divider_x, H - 96)], fill=(255, 255, 255, 26), width=1)

    mono = font("CascadiaMono.ttf", 13)
    bold = font("bahnschrift.ttf", 32, "Bold")
    small = font("CascadiaMono.ttf", 13)
    tx = divider_x + 44
    ty = 152

    draw_tracked(d, (tx, ty), "COMPATIBILITY LAYER", mono, hx(AMBER), 2.4)
    d.text((tx, ty + 30), "ONE PROFILE", font=bold, fill=hx(INK))
    d.line([(tx, ty + 96), (tx + right_w - 36, ty + 96)], fill=(255, 255, 255, 26), width=1)
    draw_tracked(d, (tx, ty + 116), "GPL-3.0-OR-LATER", small, hx(DIM), 1.8)
    draw_tracked(d, (tx, ty + 146), "XBOX SERIES · WINDOWS", small, hx(DIM2), 1.8)

    fine = font("CascadiaMono.ttf", 10)
    draw_tracked(d, (margin, H - 44),
                 "GOZVI GROUP · INDEPENDENT RESEARCH · NOT AFFILIATED WITH ROCKSTAR GAMES OR TAKE-TWO INTERACTIVE",
                 fine, hx(DIM2), 1.6)
    return img.convert("RGB")


def render_og(W=1200, H=630):
    img = grad_rgb((W, H), (0, 0, W, H), [(0.0, PANEL), (0.6, BG), (1.0, "#08060C")], 90).convert("RGBA")
    img = Image.alpha_composite(img, radial((W, H), (W * 0.5, H * 0.3), int(W * 0.46), VIOLET, 0.30))
    img = Image.alpha_composite(img, radial((W, H), (W * 0.5, H * 1.02), int(W * 0.42), PINK, 0.10))
    img = add_grid(img, 84, 5)
    img = add_grain(img, 1.7)

    u = 17
    lock = render_lockup(u=u, bg=None, pad=1, stacked=True)
    lw, lh = lock.size
    top = 74
    img.alpha_composite(lock, ((W - lw) // 2, top))

    d = ImageDraw.Draw(img)
    cx = W // 2
    tag = font("bahnschrift.ttf", 30, "SemiBold")
    mono = font("CascadiaMono.ttf", 13)
    tag_y = top + lh + 26
    draw_tracked_center(d, cx, tag_y, "One build. The best of both forks.", tag, hx(INK), 0.4)

    sub = "XBOX SERIES COMPATIBILITY · GPL-3.0-OR-LATER"
    sw = text_width(d, sub, mono, 2.2)
    sub_y = tag_y + 48
    d.line([(cx - sw / 2 - 46, sub_y + 8), (cx - sw / 2 - 16, sub_y + 8)], fill=hx(AMBER), width=1)
    d.line([(cx + sw / 2 + 16, sub_y + 8), (cx + sw / 2 + 46, sub_y + 8)], fill=hx(VIOLET), width=1)
    draw_tracked_center(d, cx, sub_y, sub, mono, hx(DIM2), 2.2)

    fine = font("CascadiaMono.ttf", 10)
    line = "Independent compatibility research · not affiliated with Rockstar Games or Take-Two Interactive"
    draw_tracked_center(d, cx, H - 44, line, fine, hx(DIM2), 0.6)
    return img.convert("RGB")


def render_avatar(size=800):
    W = H = size
    img = tile((W, H))
    img = Image.alpha_composite(img, radial((W, H), (W * 0.5, H * 0.42), int(W * 0.42), VIOLET, 0.26))
    u = int(round(size * 0.70 / VI_W))
    ox, oy = (W - VI_W * u) // 2, (H - 9 * u) // 2
    m = glyph_mask(VI, u, ox, oy, (W, H))
    img = Image.alpha_composite(img, tint(m.filter(ImageFilter.GaussianBlur(u * 0.8)), PINK, 0.28))
    img = Image.alpha_composite(img, fill_grad(m, (W, H), (ox, oy, ox + VI_W * u, oy + 9 * u), BRAND_STOPS))
    img = add_scanlines(img, max(3, u // 5), 7)

    inset = int(size * 0.045)
    grad = grad_rgb((W, H), (inset, inset, W - inset, H - inset), BRAND_STOPS)
    stroke = Image.new("L", (W, H), 0)
    ImageDraw.Draw(stroke).rounded_rectangle([inset, inset, W - inset - 1, H - inset - 1],
                                             radius=int(size * 0.10), outline=255, width=2)
    ring = Image.composite(grad.convert("RGBA"), Image.new("RGBA", (W, H), (0, 0, 0, 0)),
                           stroke.point(lambda v: int(v * 0.7)))
    return Image.alpha_composite(img, ring).convert("RGB")


def render_matrix():
    """Light-on-dark and dark-on-light lockup matrix, labelled."""
    cell_w, cell_h, gap = 900, 300, 36
    W = 2 * cell_w + gap * 3
    H = 3 * cell_h + gap * 4 + 64
    img = Image.new("RGBA", (W, H), hx("#0A0910") + (255,))
    d = ImageDraw.Draw(img)
    mono = font("CascadiaMono.ttf", 12)

    draw_tracked(d, (gap, 28), "LOCKUP MATRIX — ONE MARK, SIX PLATES", mono, hx(DIM), 2.4)

    plates = [
        ("dark", "full", "FULL COLOUR ON DARK — DEFAULT"),
        ("light", "light", "DARK-ON-LIGHT — FULL COLOUR"),
        ("gradient", "white", "WHITE ON THE BRAND GRADIENT"),
        ("dark", "white", "WHITE ON DARK — ONE INK"),
        ("light", "black", "BLACK ON LIGHT — ONE INK"),
        ("solid", "white", "WHITE ON SOLID VIOLET"),
    ]
    for i, (bg_kind, mode, label) in enumerate(plates):
        cx = gap + (i % 2) * (cell_w + gap)
        cy = 64 + gap + (i // 2) * (cell_h + gap)
        if bg_kind == "dark":
            cell = grad_rgb((cell_w, cell_h), (0, 0, cell_w, cell_h), [(0.0, PANEL), (1.0, BG)], 90).convert("RGBA")
            cell = Image.alpha_composite(cell, radial((cell_w, cell_h), (cell_w * .6, cell_h * .2),
                                                       int(cell_w * .35), VIOLET, 0.22))
        elif bg_kind == "light":
            cell = grad_rgb((cell_w, cell_h), (0, 0, cell_w, cell_h),
                            [(0.0, "#FBFAFD"), (1.0, "#EFEBF6")], 90).convert("RGBA")
        elif bg_kind == "gradient":
            cell = grad_rgb((cell_w, cell_h), (0, 0, cell_w, cell_h), BRAND_STOPS).convert("RGBA")
        else:
            cell = Image.new("RGBA", (cell_w, cell_h), hx(VIOLET) + (255,))
        img.alpha_composite(cell, (cx, cy))

        lock = render_lockup(u=13, mode=mode, bg=None, pad=0, glitch=(bg_kind != "light"))
        lw, lh = lock.size
        img.alpha_composite(lock, (cx + (cell_w - lw) // 2, cy + (cell_h - lh) // 2 - 10))

        tone = (255, 255, 255, 190) if bg_kind in ("gradient", "solid") else (
            hx(DIM2) if bg_kind == "light" else (255, 255, 255, 105))
        draw_tracked(d, (cx + 24, cy + cell_h - 32), label, mono, tone, 1.8)
    return img.convert("RGB")


# --------------------------------------------------------------------------- vector outlines


def contour_paths(cells, scale=1.0, ox=0.0, oy=0.0):
    """Trace the union of cells into orthogonal polygons and return SVG path data."""
    cells = set(cells)
    edges = {}
    for (c, r) in cells:
        if (c, r - 1) not in cells:
            edges.setdefault((c, r), []).append((1, 0))
        if (c + 1, r) not in cells:
            edges.setdefault((c + 1, r), []).append((0, 1))
        if (c, r + 1) not in cells:
            edges.setdefault((c + 1, r + 1), []).append((-1, 0))
        if (c - 1, r) not in cells:
            edges.setdefault((c, r + 1), []).append((0, -1))

    todo = {(p, dd) for p, ds in edges.items() for dd in ds}
    paths = []
    while todo:
        start, d0 = todo.pop()
        loop = [(start, d0)]
        pt, d = start, d0
        while True:
            pt = (pt[0] + d[0], pt[1] + d[1])
            if pt == start:
                break
            outs = [e for e in edges.get(pt, []) if (pt, e) in todo]
            if not outs:
                break
            if len(outs) > 1:
                pref = [(-d[1], d[0]), d, (d[1], -d[0]), (-d[0], -d[1])]
                outs.sort(key=lambda e: pref.index(e) if e in pref else 9)
            nxt = outs[0]
            todo.discard((pt, nxt))
            loop.append((pt, nxt))
            d = nxt
        pts = [loop[0][0]]
        for (p, dd) in loop:
            pts.append((p[0] + dd[0], p[1] + dd[1]))
        simp = [pts[0]]
        for i in range(1, len(pts) - 1):
            a, b, c = simp[-1], pts[i], pts[i + 1]
            if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) != 0:
                simp.append(b)
        if len(simp) < 3:
            continue
        cmd = [f"M{simp[0][0] * scale + ox:g} {simp[0][1] * scale + oy:g}"]
        for i in range(1, len(simp)):
            x, y = simp[i]
            px, py = simp[i - 1]
            if abs(y - py) < 1e-9:
                cmd.append(f"h{(x - px) * scale:g}")
            elif abs(x - px) < 1e-9:
                cmd.append(f"v{(y - py) * scale:g}")
            else:
                cmd.append(f"L{x * scale + ox:g} {y * scale + oy:g}")
        cmd.append("Z")
        paths.append("".join(cmd))
    return paths


def svg_gradient_def(bbox, stops, gid="vi"):
    x0, y0, x1, y1 = bbox
    a = math.radians(BRAND_ANGLE)
    dx, dy = math.sin(a), -math.cos(a)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    half = ((x1 - x0) * abs(dx) + (y1 - y0) * abs(dy)) / 2
    body = "".join(f'<stop offset="{p*100:g}%" stop-color="{c}"/>' for p, c in stops)
    return (f'<linearGradient id="{gid}" x1="{cx-dx*half:.2f}" y1="{cy-dy*half:.2f}" '
            f'x2="{cx+dx*half:.2f}" y2="{cy+dy*half:.2f}" gradientUnits="userSpaceOnUse">'
            f'{body}</linearGradient>')


def lockup_geometry(stacked=False, u=24, pad_cells=2):
    cy, vi, (x0, y0, x1, y1) = lockup_cells(stacked)
    W = (x1 - x0 + 1 + pad_cells * 2) * u
    H = (y1 - y0 + 1 + pad_cells * 2) * u
    ox, oy = (pad_cells - x0) * u, (pad_cells - y0) * u
    return cy, vi, ox, oy, u, W, H


def lockup_svg(flat=None, stacked=False, u=24):
    """True outlines: contour-traced paths, one path per letterform group."""
    cy, vi, ox, oy, u, W, H = lockup_geometry(stacked, u)
    ink = {"white": "#FFFFFF", "black": "#000000"}.get(flat, "#F3F1F7")
    vx0 = min(ox + c * u for c, r in vi)
    vx1 = max(ox + (c + 1) * u for c, r in vi)
    vy0 = min(oy + r * u for c, r in vi)
    vy1 = max(oy + (r + 1) * u for c, r in vi)
    defs = "" if flat else svg_gradient_def((vx0, vy0, vx1, vy1), BRAND_STOPS)
    d_goz = " ".join(contour_paths(cy, u, ox, oy))
    d_vi = " ".join(contour_paths(vi, u, ox, oy))
    base = oy + BASELINE_ROW * u
    fill_vi = ink if flat else "url(#vi)"
    title = "GozVI" + (" stacked wordmark" if stacked else " wordmark")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'role="img" aria-label="{title}">'
            f'<title>{title}</title>'
            f'<desc>Original pixel wordmark: GOZ in pixel type, VI in the amber to pink to violet gradient.</desc>'
            f'<defs>{defs}</defs>'
            f'<g transform="translate(0 {base:g}) skewX({-SHEAR_DEG:g}) translate(0 {-base:g})">'
            f'<path d="{d_goz}" fill="{ink}" fill-rule="evenodd"/></g>'
            f'<path d="{d_vi}" fill="{fill_vi}" fill-rule="evenodd"/></svg>')


def mark_svg(u=24, plate=False):
    ox, oy = 2 * u, 2 * u
    W, H = (VI_W + 4) * u, 13 * u
    defs = svg_gradient_def((ox, oy, ox + VI_W * u, oy + 9 * u), BRAND_STOPS)
    d_vi = " ".join(contour_paths(VI, u, ox, oy))
    bg = f'<rect width="{W}" height="{H}" fill="{BG}"/>' if plate else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'role="img" aria-label="GozVI mark"><title>GozVI mark</title>'
            f'<desc>The VI mark on its own, for app tiles and avatars.</desc>'
            f'<defs>{defs}</defs>{bg}<path d="{d_vi}" fill="url(#vi)" fill-rule="evenodd"/></svg>')


def micro_svg(u=8):
    ox, oy = 2 * u, 2 * u
    W, H = (MICRO_W + 4) * u, (MICRO_H + 4) * u
    defs = svg_gradient_def((ox, oy, ox + MICRO_W * u, oy + MICRO_H * u), BRAND_STOPS)
    d = " ".join(contour_paths(MICRO, u, ox, oy))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'role="img" aria-label="GozVI micro mark"><title>GozVI micro mark</title>'
            f'<desc>Simplified mark for 24 px and below.</desc>'
            f'<defs>{defs}</defs><path d="{d}" fill="url(#vi)" fill-rule="evenodd"/></svg>')


# --------------------------------------------------------------------------- motion


def render_gif(path, frames=25, duration=120, u=16):
    """3-second glitch loop: a fixed plate, only the tear and the fringe step."""
    beats = {0: 2.4, 1: 2.0, 2: 1.4, 10: 1.8, 11: 2.6, 12: 1.6, 18: 1.5}

    out = []
    for i in range(frames):
        s = beats.get(i, 0.55 + 0.25 * math.sin(i / frames * 2 * math.pi))
        out.append(render_lockup(u=u, bg="dark", pad=1, strength=s, phase=i / frames).convert("RGB"))
    W, H = out[0].size

    pal = out[0].quantize(colors=220, method=Image.MEDIANCUT, dither=Image.NONE)
    pframes = [fr.quantize(palette=pal, dither=Image.NONE) for fr in out]
    pframes[0].save(path, save_all=True, append_images=pframes[1:],
                    duration=duration, loop=0, optimize=False, disposal=1)
    return (W, H)

TOKENS = {
    "name": "GozVI",
    "version": "1.0.0",
    "updated": "2026-12-23",
    "license": "GPL-3.0-or-later",
    "palette": "GozVI neon",
    "group": "GozVI Group",
    "disclaimer": "GozVI is an independent compatibility-research project. Not affiliated with, endorsed by, or sponsored by Rockstar Games or Take-Two Interactive.",
    "color": {
        "bg": BG, "panel": PANEL, "panel-2": PANEL2, "ink": INK,
        "dim": DIM, "dim-2": DIM2, "amber": AMBER, "pink": PINK, "violet": VIOLET,
        "hairline": "rgba(255,255,255,0.07)",
        "hairline-strong": "rgba(255,255,255,0.12)",
    },
    "gradient": {
        "brand": {
            "angle": BRAND_ANGLE,
            "stops": [{"at": p, "color": c} for p, c in BRAND_STOPS],
            "css": f"linear-gradient({BRAND_ANGLE}deg, {AMBER} 0%, {PINK} 52%, {VIOLET} 100%)",
            "use": "the VI, avatar ring, headline accents, focus states",
        },
        "wash": {"css": "radial-gradient(120% 90% at 50% 0%, rgba(118,56,232,.16), transparent 70%)",
                 "use": "page and panel backgrounds"},
    },
    "radius": RADII,
    "space": SPACE,
    "type": {"family": FONTS,
             "scale": [{"name": n, "size": s, "lineHeight": lh, "weight": w, "tracking": tr}
                       for n, s, lh, w, tr in TYPE_SCALE]},
    "shadow": SHADOWS,
    "motion": {"fast": "120ms", "base": "200ms", "slow": "420ms", "loop": "3000ms",
               "ease": "cubic-bezier(.2,.8,.2,1)", "ease-out": "cubic-bezier(.16,1,.3,1)"},
    "logo": {
        "lockupAspect": round((GOZ_W + VI_GAP + VI_W) / 11, 4),
        "stackedAspect": round(max(GOZ_W, VI_W) / 19, 4),
        "clearSpace": "0.25 x lockup height on every side",
        "minWidthPx": 160, "minMarkPx": 24, "plainMarkBelowPx": 64, "gridUnitPx": 32,
    },
    "assets": {"icons": [1024, 512, 256, 128, 64, 48, 32, 24, 16], "touch": 180,
               "banner": [1500, 500], "og": [1200, 630], "avatar": 800, "glitchGif": [816, 240]},
}

TOKENS_CSS = """/* GozVI design tokens - generated by build_brand.py; edit the generator, not this file */
:root {{
  /* palette */
  --gz-bg: {bg};
  --gz-panel: {panel};
  --gz-panel-2: {panel2};
  --gz-ink: {ink};
  --gz-dim: {dim};
  --gz-dim-2: {dim2};
  --gz-amber: {amber};
  --gz-pink: {pink};
  --gz-violet: {violet};
  --gz-hairline: rgba(255,255,255,.07);
  --gz-hairline-strong: rgba(255,255,255,.12);

  /* gradients */
  --gz-grad-brand: {grad};
  --gz-grad-wash: radial-gradient(120% 90% at 50% 0%, rgba(118,56,232,.16), transparent 70%);

  /* type */
  --gz-font-display: {f_display};
  --gz-font-text: {f_text};
  --gz-font-mono: {f_mono};
{type_vars}

  /* radii */
{radius_vars}

  /* space */
{space_vars}

  /* shadow and glow */
{shadow_vars}

  /* motion */
  --gz-ease: cubic-bezier(.2,.8,.2,1);
  --gz-ease-out: cubic-bezier(.16,1,.3,1);
  --gz-fast: 120ms;
  --gz-base: 200ms;
  --gz-slow: 420ms;
  --gz-loop: 3000ms;
}}

/* helpers */
.gz-gradient-text {{
  background: var(--gz-grad-brand);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}}
.gz-hairline {{ border: 1px solid var(--gz-hairline); }}
.gz-glow-pink {{ box-shadow: var(--gz-shadow-glow-pink); }}
.gz-glow-violet {{ box-shadow: var(--gz-shadow-glow-violet); }}
.gz-panel {{
  background: var(--gz-panel);
  border: 1px solid var(--gz-hairline);
  border-radius: var(--gz-radius-lg);
}}
.gz-label {{
  font-family: var(--gz-font-mono);
  font-size: 12px;
  letter-spacing: .14em;
  text-transform: uppercase;
  color: var(--gz-dim);
}}
"""


def tokens_css():
    type_vars = []
    for n, s, lh, w, tr in TYPE_SCALE:
        type_vars.append(f"  --gz-text-{n}: {s}px;\n  --gz-text-{n}-lh: {lh};")
    return TOKENS_CSS.format(
        bg=BG, panel=PANEL, panel2=PANEL2, ink=INK, dim=DIM, dim2=DIM2,
        amber=AMBER, pink=PINK, violet=VIOLET,
        grad=f"linear-gradient({BRAND_ANGLE}deg, {AMBER} 0%, {PINK} 52%, {VIOLET} 100%)",
        f_display=FONTS["display"], f_text=FONTS["text"], f_mono=FONTS["mono"],
        type_vars="\n".join(type_vars),
        radius_vars="\n".join(f"  --gz-radius-{k}: {v}px;" for k, v in RADII.items()),
        space_vars="\n".join(f"  --gz-space-{k}: {v}px;" for k, v in SPACE.items()),
        shadow_vars="\n".join(f"  --gz-shadow-{k}: {v};" for k, v in SHADOWS.items()),
    )


# --------------------------------------------------------------------------- build

MANIFEST = []


def save(obj, out_dir, name, purpose, group="lockup"):
    path = os.path.join(out_dir, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if name.endswith(".png"):
        obj.save(path, "PNG", optimize=True)
        w, h = obj.size
    elif name.endswith(".svg"):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(obj)
        w = h = None
    else:
        w = h = None
    MANIFEST.append({"file": name.replace("\\", "/"), "w": w, "h": h,
                     "group": group, "purpose": purpose})
    return path


def build_rasters(out_dir):
    os.makedirs(out_dir, exist_ok=True)

    save(render_lockup(u=32, bg="dark").convert("RGB"), out_dir, "gozvi-lockup-dark.png",
         "Primary horizontal lockup on the brand dark plate.", "lockup")
    save(render_lockup(u=32, bg=None), out_dir, "gozvi-lockup-transparent.png",
         "Same lockup with alpha, for overlays on dark surfaces.", "lockup")
    save(render_lockup(u=32, bg="light", mode="light").convert("RGB"), out_dir, "gozvi-lockup-light.png",
         "Dark-on-light lockup: ink wordmark, gradient VI kept.", "lockup")
    save(render_lockup(u=32, bg=None, mode="white"), out_dir, "gozvi-lockup-white.png",
         "Single-colour white, no glitch or glow, for one-ink reproduction.", "lockup")
    save(render_lockup(u=32, bg=None, mode="black"), out_dir, "gozvi-lockup-black.png",
         "Single-colour black, no glitch or glow, for print and light plates.", "lockup")
    save(render_lockup(u=32, bg="dark", stacked=True).convert("RGB"), out_dir, "gozvi-lockup-stacked-dark.png",
         "Two-line stacked lockup on dark, for square and tall placements.", "lockup")
    save(render_lockup(u=32, bg=None, stacked=True), out_dir, "gozvi-lockup-stacked-transparent.png",
         "Two-line stacked lockup with alpha.", "lockup")

    save(render_mark(1024).convert("RGB"), out_dir, "gozvi-mark-square.png",
         "Mark-only square, 1:1, for avatars and store tiles.", "mark")
    save(render_mark(1024), out_dir, "gozvi-mark-square-transparent.png",
         "Mark-only square with alpha, for compositing.", "mark")
    save(render_legibility_strip(), out_dir, "gozvi-micro-proof.png",
         "Native-size micro-mark proof at 16/24/32/48 on dark and on light.", "mark")
    save(render_matrix(), out_dir, "gozvi-lockup-matrix.png",
         "Light-on-dark and dark-on-light lockup matrix with captions.", "lockup")

    save(lockup_svg(u=24), out_dir, "gozvi-lockup.svg",
         "Vector lockup as traced outlines with the gradient VI; no fringes or glow.", "vector")
    save(lockup_svg(flat="white", u=24), out_dir, "gozvi-lockup-white.svg",
         "Single-colour white vector lockup, traced outlines.", "vector")
    save(lockup_svg(flat="black", u=24), out_dir, "gozvi-lockup-black.svg",
         "Single-colour black vector lockup, traced outlines.", "vector")
    save(lockup_svg(stacked=True, u=24), out_dir, "gozvi-lockup-stacked.svg",
         "Stacked two-line vector lockup, traced outlines.", "vector")
    save(mark_svg(u=24), out_dir, "gozvi-mark.svg",
         "Vector VI mark on its own, traced outlines.", "vector")
    save(micro_svg(u=8), out_dir, "gozvi-mark-micro.svg",
         "Micro-mark vector for 24 px and below.", "vector")

    for s in (1024, 512, 256, 128, 64, 48, 32, 24, 16):
        mark_kind = "micro mark" if s <= 64 else "pixel VI"
        save(render_icon(s), out_dir, f"icons/icon-{s}.png",
             f"{s}px app icon, {mark_kind}.", "icon")
    save(render_icon(1024), out_dir, "gozvi-icon.png",
         "Alias of icons/icon-1024.png, kept for existing references.", "icon")

    ico_sizes = [16, 24, 32, 48, 64, 128, 256]
    frames = [render_icon(s, radius_pct=0.2).convert("RGBA") for s in ico_sizes]
    ico_path = os.path.join(out_dir, "icons", "favicon.ico")
    frames[-1].save(ico_path, format="ICO", sizes=[(s, s) for s in ico_sizes],
                    append_images=frames[:-1])
    MANIFEST.append({"file": "icons/favicon.ico", "w": 256, "h": 256, "group": "icon",
                     "purpose": "Multi-size favicon: 16, 24, 32, 48, 64, 128, 256."})

    save(render_mark(180).convert("RGB"), out_dir, "icons/touch-180.png",
         "Apple touch tile, full bleed so the OS applies its own corner mask.", "icon")

    save(render_banner(), out_dir, "social/banner-1500x500.png",
         "Wide banner for repo headers and social covers.", "social")
    save(render_og(), out_dir, "social/og-1200x630.png",
         "Open-graph card with the positioning line.", "social")
    save(render_avatar(800), out_dir, "social/avatar-800x800.png",
         "Square avatar with the gradient ring.", "social")

    gif_path = os.path.join(out_dir, "social/glitch-loop.gif")
    w, h = render_gif(gif_path)
    MANIFEST.append({"file": "social/glitch-loop.gif", "w": w, "h": h, "group": "motion",
                     "purpose": "3-second glitch loop: 25 frames at 120 ms, for the site."})


def build_tokens(out_dir):
    with open(os.path.join(out_dir, "tokens.json"), "w", encoding="utf-8") as fh:
        json.dump(TOKENS, fh, indent=2)
        fh.write("\n")
    with open(os.path.join(out_dir, "tokens.css"), "w", encoding="utf-8") as fh:
        fh.write(tokens_css())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--skip-sheet", action="store_true")
    ap.add_argument("--skip-raster", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    out = os.path.abspath(args.out)

    if not args.skip_raster:
        build_rasters(out)
        build_tokens(out)
        with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as fh:
            json.dump(MANIFEST, fh, indent=2)
            fh.write("\n")

    if not args.skip_sheet:
        import build_sheet
        build_sheet.render(out, MANIFEST, TOKENS)

    if args.check:
        for m in sorted(MANIFEST, key=lambda m: (m["group"], m["file"])):
            size = f'{m["w"]}x{m["h"]}' if m["w"] else "vector"
            print(f'{m["group"]:8s} {m["file"]:44s} {size}')
        print(f"\n{len(MANIFEST)} assets")


if __name__ == "__main__":
    main()
