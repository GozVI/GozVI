#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 GozVI

"""Assemble the GozVI HTML deliverables from the kit's own geometry.

Called by build_brand.py, or directly:

    python build_sheet.py [--out <folder>]

Writes brand-sheet.html, rationale.html and glitch-demo.html. Every figure is
generated from build_brand (paths, guides, palette, contrast ratios, manifest),
so the pages cannot drift from the assets.
"""

import argparse
import base64
import io
import os
import re
import sys

from PIL import Image

# A .pyc for the sibling module would record this folder's absolute path.
sys.dont_write_bytecode = True
import build_brand as B  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


# --------------------------------------------------------------------------- helpers


def data_uri(path, max_w=None):
    im = Image.open(path)
    if max_w and im.size[0] > max_w:
        k = max_w / im.size[0]
        im = im.convert("RGBA").resize((max_w, round(im.size[1] * k)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def lum(hexc):
    r, g, b = [c / 255 for c in B.hx(hexc)]
    f = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def inline(svg, cls="", suffix="", vi_fill=None):
    """Turn a standalone SVG into an inline, CSS-sizeable one with unique ids."""
    vb = re.search(r'viewBox="([^"]+)"', svg).group(1)
    body = svg[svg.index(">", svg.index("<svg")) + 1:svg.rindex("</svg>")]
    if suffix:
        body = body.replace('id="vi"', f'id="vi{suffix}"').replace('url(#vi)', f'url(#vi{suffix})')
    if vi_fill:
        body = body.replace(f'url(#vi{suffix})', vi_fill).replace("url(#vi)", vi_fill)
    return (f'<svg class="{cls}" viewBox="{vb}" xmlns="http://www.w3.org/2000/svg" '
            f'role="img" aria-label="GozVI lockup">{body}</svg>')


def ladder(rows, cell):
    return "".join(cell(*r) for r in rows)


# --------------------------------------------------------------------------- figures


def construction_svg(u=24):
    """The lockup over its cell grid with cap, x-height, baseline and descender guides."""
    cy, vi, (x0, y0, x1, y1) = B.lockup_cells(False)
    pad = 1
    W = (x1 - x0 + 1 + pad * 2) * u
    H = (y1 - y0 + 1 + pad * 2) * u
    ox = (pad - x0) * u
    oy = (pad - y0) * u
    left = 118
    grid = []
    for c in range(-pad, x1 + pad + 1):
        x = ox + c * u
        w = 1 if c % 5 else 1.4
        grid.append(f'<line x1="{x}" y1="0" x2="{x}" y2="{H}" stroke="rgba(255,255,255,{0.07 if c%5 else 0.16})" stroke-width="{w}"/>')
    for r in range(y0 - pad, y1 + pad + 1):
        y = oy + r * u
        grid.append(f'<line x1="0" y1="{y}" x2="{W}" y2="{y}" stroke="rgba(255,255,255,{0.07 if r%5 else 0.16})" stroke-width="1"/>')

    guides = [
        (-2, "VI top", B.AMBER),
        (0, "cap height", B.DIM),
        (2, "counter top", B.DIM),
        (6, "baseline", B.PINK),
        (8, "VI foot", B.DIM2),
    ]
    gl = []
    for r, label, colour in guides:
        y = oy + r * u
        gl.append(f'<line x1="-{left-14}" y1="{y}" x2="{W}" y2="{y}" stroke="{colour}" '
                  f'stroke-width="1" stroke-dasharray="5 5" opacity=".8"/>')
        gl.append(f'<text x="-{left-10}" y="{y+4}" fill="{colour}" font-family="Cascadia Mono, monospace" '
                  f'font-size="11">{label}</text>')
    lock = inline(B.lockup_svg(u=u), cls="ov")
    return (f'<svg class="fig" viewBox="-{left} 0 {W+left} {H}" xmlns="http://www.w3.org/2000/svg" '
            f'role="img" aria-label="Wordmark construction grid">'
            f'<g opacity=".9">{"".join(grid)}</g>{"".join(gl)}{lock}</svg>')


def clearspace_svg(u=22):
    """Clear space equal to a quarter of the lockup height on all four sides."""
    cy, vi, (x0, y0, x1, y1) = B.lockup_cells(False)
    gw, gh = x1 - x0 + 1, y1 - y0 + 1
    clear = gh * u / 4
    pad = 1
    W = (gw + pad * 2) * u + clear * 2
    H = (gh + pad * 2) * u + clear * 2
    ox = clear + (pad - x0) * u
    oy = clear + (pad - y0) * u
    bx0, by0 = ox + x0 * u, oy + y0 * u
    bx1, by1 = ox + (x1 + 1) * u, oy + (y1 + 1) * u
    lock = inline(B.lockup_svg(u=u))
    return (f'<svg class="fig" viewBox="0 0 {W:.0f} {H:.0f}" xmlns="http://www.w3.org/2000/svg" '
            f'role="img" aria-label="Clear space diagram">'
            f'<rect x="{bx0:.0f}" y="{by0:.0f}" width="{bx1-bx0:.0f}" height="{by1-by0:.0f}" '
            f'fill="rgba(255,255,255,.03)" stroke="rgba(255,255,255,.16)" stroke-width="1"/>'
            f'<rect x="{bx0-clear:.0f}" y="{by0-clear:.0f}" width="{bx1-bx0+2*clear:.0f}" '
            f'height="{by1-by0+2*clear:.0f}" fill="none" stroke="{B.PINK}" stroke-width="1.4" '
            f'stroke-dasharray="7 6" opacity=".85"/>'
            f'<line x1="{bx0:.0f}" y1="{by0-clear/2:.0f}" x2="{bx0-clear:.0f}" y2="{by0-clear/2:.0f}" '
            f'stroke="{B.AMBER}" stroke-width="1"/>'
            f'<text x="{bx0-clear/2:.0f}" y="{by0-clear/2-10:.0f}" fill="{B.AMBER}" '
            f'text-anchor="middle" font-family="Cascadia Mono, monospace" font-size="13">¼ H</text>'
            f'<text x="{bx0-clear/2:.0f}" y="{by0-clear/2+18:.0f}" fill="rgba(255,255,255,.4)" '
            f'text-anchor="middle" font-family="Cascadia Mono, monospace" font-size="10">clear</text>'
            f'<text x="{bx1-clear/2:.0f}" y="{by1+clear/2+4:.0f}" fill="{B.PINK}" '
            f'text-anchor="middle" font-family="Cascadia Mono, monospace" font-size="12">¼ H</text>'
            f'{lock}</svg>')


# --------------------------------------------------------------------------- tables


def palette_rows():
    roles = [
        ("bg", "page background", "the only full-bleed dark", "—"),
        ("panel", "panels and cards", "surfaces above bg", f'{contrast(B.PANEL, B.INK):.1f}:1 with ink'),
        ("panel-2", "raised panel", "hover and nested surfaces", f'{contrast(B.PANEL2, B.INK):.1f}:1 with ink'),
        ("ink", "primary text", "body, headings, wordmark", f'{contrast(B.BG, B.INK):.1f}:1 on bg'),
        ("dim", "secondary text", "supporting copy, meta", f'{contrast(B.BG, B.DIM):.1f}:1 on bg'),
        ("dim-2", "tertiary text", "labels, disabled, rules", f'{contrast(B.BG, B.DIM2):.1f}:1 on bg'),
        ("amber", "accent start", "gradient start, highlights, warnings-free", "decorative"),
        ("pink", "accent core", "gradient midpoint, focus, live state", f'{contrast(B.BG, B.PINK):.1f}:1 on bg'),
        ("violet", "accent end", "gradient end, depth, night", "decorative"),
    ]
    out = []
    for key, role, use, note in roles:
        hexc = B.PALETTE[key]
        text_on = "#07060A" if contrast(hexc, "#07060A") > contrast(hexc, "#FFFFFF") else "#FFFFFF"
        out.append(
            f'<div class="sw"><div class="chip" style="background:{hexc};color:{text_on}">'
            f'<span>{hexc}</span></div><div class="swmeta"><b>{key}</b>'
            f'<span>{role}</span><span class="muted">{use}</span><span class="note">{note}</span></div></div>')
    hair = ('<div class="sw"><div class="chip hair"></div><div class="swmeta"><b>hairline</b>'
            '<span>1px borders and dividers</span><span class="muted">rgba(255,255,255,.07)</span>'
            '<span class="note">never a fill, only a rule</span></div></div>')
    return "".join(out) + hair


def type_rows():
    rows = []
    for name, size, lh, weight, track in B.TYPE_SCALE:
        sample = "One build. The best of both forks." if name in ("body", "body-lg") else "GozVI"
        cls = "spec" if name not in ("display", "h1") else "spec big"
        rows.append(
            f'<tr><td class="mono">{name}</td><td class="mono">{size}</td>'
            f'<td class="mono">{lh}</td><td class="mono">{weight}</td><td class="mono">{track}</td>'
            f'<td><span class="{cls}" style="font-size:{min(size, 46)}px;line-height:{lh};'
            f'font-weight:{weight};letter-spacing:{track}">{sample}</span></td></tr>')
    return "".join(rows)


def space_rows():
    bars = []
    for k, v in B.SPACE.items():
        w = max(4, v)
        bars.append(f'<div class="sp"><span class="mono">--gz-space-{k}</span>'
                    f'<span class="bar" style="width:{w}px"></span><span class="mono muted">{v}px</span></div>')
    return "".join(bars)


def radius_rows():
    return "".join(
        f'<div class="rad"><div class="rbox" style="border-radius:{min(v, 48)}px"></div>'
        f'<span class="mono">{k} · {v}px</span></div>' for k, v in B.RADII.items() if k != "pill")


def glow_rows():
    samples = [
        ("glow-pink", B.SHADOWS["glow-pink"], B.PINK),
        ("glow-violet", B.SHADOWS["glow-violet"], B.VIOLET),
        ("glow-amber", B.SHADOWS["glow-amber"], B.AMBER),
        ("panel", B.SHADOWS["panel"], B.DIM2),
    ]
    return "".join(
        f'<div class="glow"><div class="gbox" style="box-shadow:{sh};border-color:{col}33"></div>'
        f'<div><b class="mono">{name}</b><code>{sh}</code></div></div>'
        for name, sh, col in samples)


def manifest_rows(manifest):
    order = {"lockup": 0, "mark": 1, "vector": 2, "icon": 3, "social": 4, "motion": 5}
    rows = []
    for m in sorted(manifest, key=lambda m: (order.get(m["group"], 9), m["file"])):
        size = f'{m["w"]}×{m["h"]}' if m["w"] else "vector"
        rows.append(f'<tr><td class="mono">{m["file"]}</td><td class="mono">{size}</td>'
                    f'<td>{m["purpose"]}</td></tr>')
    return "".join(rows)


# --------------------------------------------------------------------------- build


def render(out, manifest=None, tokens=None):
    manifest = manifest or []
    os.makedirs(out, exist_ok=True)

    def p(rel):
        return os.path.join(out, rel)

    # ---- inline vectors
    svg_full = inline(B.lockup_svg(u=24), cls="lockup", suffix="s")
    svg_dark_plate = inline(B.lockup_svg(u=24), cls="lockup", suffix="p")
    svg_white = inline(B.lockup_svg(flat="white", u=24), cls="lockup", suffix="w")
    svg_black = inline(B.lockup_svg(flat="black", u=24), cls="lockup", suffix="b")
    svg_stacked = inline(B.lockup_svg(stacked=True, u=24), cls="lockup stacked", suffix="t")
    svg_mark = inline(B.mark_svg(u=24), cls="mark", suffix="m")
    svg_micro = inline(B.micro_svg(u=8), cls="mark micro", suffix="c")

    chroma_a = inline(B.lockup_svg(flat="white", u=24), cls="lockup", suffix="ca").replace('fill="#FFFFFF"', 'fill="#FFA83E"')
    chroma_b = inline(B.lockup_svg(flat="white", u=24), cls="lockup", suffix="cb").replace('fill="#FFFFFF"', 'fill="#7638E8"')

    dont_vi = inline(B.lockup_svg(u=18), cls="lockup", suffix="d1", vi_fill="#00ECFF")
    dont_naive = inline(B.lockup_svg(flat="white", u=18), cls="lockup", suffix="d2")

    icons = "".join(
        f'<figure class="ic"><img src="{data_uri(p(f"icons/icon-{s}.png"))}" width="{s}" height="{s}" '
        f'alt="{s} pixel icon"><figcaption class="mono">{s}</figcaption></figure>'
        for s in (16, 24, 32, 48, 64, 128, 256) if os.path.exists(p(f"icons/icon-{s}.png")))

    gif = p("social/glitch-loop.gif")
    gif_frames = ""
    if os.path.exists(gif):
        im = Image.open(gif)
        frames = []
        for i in (0, 7, 14):
            im.seek(i)
            buf = io.BytesIO()
            im.convert("RGB").resize((im.size[0] // 2, im.size[1] // 2), Image.LANCZOS).save(buf, "PNG")
            frames.append('<img src="data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode() + '" alt="glitch loop frame">')
        gif_frames = "".join(frames)

    def size_of(name, fallback="—"):
        for m in manifest:
            if m["file"] == name and m["w"]:
                return f'{m["w"]} × {m["h"]}'
        return fallback

    subs = {
        "SZ_DARK": size_of("gozvi-lockup-dark.png"),
        "SZ_LIGHT": size_of("gozvi-lockup-light.png"),
        "SZ_MATRIX": size_of("gozvi-lockup-matrix.png"),
        "SZ_PROOF": size_of("gozvi-micro-proof.png"),
        "SZ_BANNER": size_of("social/banner-1500x500.png"),
        "SZ_OG": size_of("social/og-1200x630.png"),
        "SZ_AVATAR": size_of("social/avatar-800x800.png"),
        "SZ_GIF": size_of("social/glitch-loop.gif"),
        "SZ_ICON1024": size_of("icons/icon-1024.png"),
        "SVG_FULL": svg_full,
        "SVG_PLATE": svg_dark_plate,
        "SVG_WHITE": svg_white,
        "SVG_BLACK": svg_black,
        "SVG_STACKED": svg_stacked,
        "SVG_MARK": svg_mark,
        "SVG_MICRO": svg_micro,
        "SVG_CHROMA_A": chroma_a,
        "SVG_CHROMA_B": chroma_b,
        "SVG_DONT_VI": dont_vi,
        "SVG_DONT_NAIVE": dont_naive,
        "CONSTRUCTION": construction_svg(),
        "CLEARSPACE": clearspace_svg(),
        "PALETTE_ROWS": palette_rows(),
        "TYPE_ROWS": type_rows(),
        "SPACE_ROWS": space_rows(),
        "RADIUS_ROWS": radius_rows(),
        "GLOW_ROWS": glow_rows(),
        "MANIFEST_ROWS": manifest_rows(manifest),
        "ICON_STRIP": icons,
        "GIF_FRAMES": gif_frames,
        "IMG_BANNER": data_uri(p("social/banner-1500x500.png"), 640),
        "IMG_OG": data_uri(p("social/og-1200x630.png"), 480),
        "IMG_AVATAR": data_uri(p("social/avatar-800x800.png"), 300),
        "IMG_MATRIX": data_uri(p("gozvi-lockup-matrix.png"), 760) if os.path.exists(p("gozvi-lockup-matrix.png")) else "",
        "IMG_PROOF": data_uri(p("gozvi-micro-proof.png"), 640) if os.path.exists(p("gozvi-micro-proof.png")) else "",
        "IMG_LOCKUP_RASTER": data_uri(p("gozvi-lockup-dark.png"), 720) if os.path.exists(p("gozvi-lockup-dark.png")) else "",
        "IMG_LIGHT_RASTER": data_uri(p("gozvi-lockup-light.png"), 720) if os.path.exists(p("gozvi-lockup-light.png")) else "",
        "GRAD_CSS": f"linear-gradient({B.BRAND_ANGLE}deg, {B.AMBER} 0%, {B.PINK} 52%, {B.VIOLET} 100%)",
        "COUNT": str(len(manifest)),
        "DATE": "23 December 2026",
        "VERSION": "1.0.0",
    }

    written = []
    for tpl, target in (("brand-sheet.template.html", "brand-sheet.html"),
                        ("rationale.template.html", "rationale.html"),
                        ("glitch-demo.template.html", "glitch-demo.html")):
        src = os.path.join(HERE, tpl)
        if not os.path.exists(src):
            continue
        html = open(src, encoding="utf-8").read()
        for k, v in subs.items():
            html = html.replace("{{" + k + "}}", v)
        path = os.path.join(out, target)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(html)
        written.append(path)
    return written


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=HERE)
    args = ap.parse_args()
    import json
    mpath = os.path.join(args.out, "manifest.json")
    manifest = json.load(open(mpath, encoding="utf-8")) if os.path.exists(mpath) else []
    for f in render(os.path.abspath(args.out), manifest):
        print("wrote", f, os.path.getsize(f) // 1024, "KB")
