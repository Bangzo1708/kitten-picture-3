#!/usr/bin/env python3
"""Cutest Kitten Picture Showdown -- procedural kitten illustration.

Draws ONE cute kitten portrait entirely from code: no embedded image
data, no network, no third-party libraries.  Only the Python standard
library (math, os, struct, sys, zlib) is used, and the output is fully
deterministic: the same seed always produces the same PNG bytes.

Design (flat, sweet, readable in one second):
  * warm cream background with a soft vignette and faint bokeh dots
  * a big kitten face filling the frame, symmetric, eyes on the camera
  * large round amber eyes with white sparkle highlights
  * pink triangle nose, little "w" mouth, rosy blush cheeks
  * triangle ears with pink insides, forehead tabby stripes
  * a knitted blanket (diagonal knit stripes + stitch dashes) at the
    bottom, wrapping the kitten like a cosy bundle
  * subtle deterministic fur speckle so the flat shapes feel soft

Output: $OUTPUT_DIR/entry.png (default /output/entry.png), 896x896,
RGB PNG, well under the 1 MiB limit.
"""

import math
import os
import struct
import sys
import zlib

# ---------------------------------------------------------------- constants

W = 896
H = 896

# Palette: warm, low-contrast, cosy.
CREAM_BG = (247, 232, 208)      # background cream
CREAM_BG_DEEP = (238, 214, 180)  # vignette edge cream
BOKEH = (255, 246, 224)         # soft background dots
FUR = (245, 165, 92)            # ginger fur
FUR_DARK = (232, 137, 59)       # tabby stripes / shading
FUR_LIGHT = (253, 214, 164)     # light fur accents
MUZZLE = (253, 238, 211)        # cream muzzle / chin
EAR_INNER = (242, 160, 168)     # pink inner ear
EAR_INNER_DEEP = (232, 122, 138)
EYE_WHITE = (255, 253, 248)
IRIS = (146, 90, 32)            # warm amber-brown iris
IRIS_DARK = (110, 64, 20)
PUPIL = (26, 18, 14)
HIGHLIGHT = (255, 255, 255)
NOSE = (232, 122, 138)          # pink nose
MOUTH = (122, 74, 52)           # mouth / outline brown
BLUSH = (245, 168, 160)
WHISKER = (255, 246, 232)
BLANKET_A = (217, 123, 106)     # terracotta knit
BLANKET_B = (194, 90, 78)       # deeper knit stripe
BLANKET_FOLD = (242, 201, 160)  # folded blanket edge
STITCH = (250, 226, 196)

# Geometry: kitten face, centred, symmetric.
CX = 448.0
HEAD_CY = 428.0
HEAD_R = 292.0

# Ears (triangles): apex, base-left, base-right.
EAR_L = ((272.0, 88.0), (168.0, 268.0), (392.0, 252.0))
EAR_R = ((624.0, 88.0), (504.0, 252.0), (728.0, 268.0))

# Eyes.
EYE_L = (332.0, 432.0)
EYE_R = (564.0, 432.0)
EYE_RX, EYE_RY = 60.0, 68.0
IRIS_R = 42.0
PUPIL_R = 20.0

# ---------------------------------------------------------------- helpers


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def lerp(a, b, t):
    return a + (b - a) * t


def smoothstep(a, b, x):
    t = clamp((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def blend(base, over, alpha):
    """Alpha-blend colour `over` onto `base`; alpha in [0, 1]."""
    return (
        int(base[0] + (over[0] - base[0]) * alpha),
        int(base[1] + (over[1] - base[1]) * alpha),
        int(base[2] + (over[2] - base[2]) * alpha),
    )


def hash01(x, y):
    """Deterministic 0..1 pseudo-random value from integer coords."""
    n = (x * 374761393 + y * 668265263) & 0xFFFFFFFF
    n ^= n >> 13
    n = (n * 1274126177) & 0xFFFFFFFF
    n ^= n >> 16
    return (n & 0xFFFFFFFF) / 4294967296.0


def in_ellipse(x, y, cx, cy, rx, ry):
    dx = (x - cx) / rx
    dy = (y - cy) / ry
    return dx * dx + dy * dy <= 1.0


def in_rot_ellipse(x, y, cx, cy, rx, ry, angle_deg):
    a = math.radians(angle_deg)
    cos_a, sin_a = math.cos(a), math.sin(a)
    dx, dy = x - cx, y - cy
    # rotate the point back by -angle, then test the axis ellipse
    px = dx * cos_a + dy * sin_a
    py = -dx * sin_a + dy * cos_a
    return (px / rx) ** 2 + (py / ry) ** 2 <= 1.0


def _tri_sign(ax, ay, bx, by, cx, cy):
    return (ax - cx) * (by - cy) - (bx - cx) * (ay - cy)


def in_triangle(x, y, tri):
    (ax, ay), (bx, by), (cx, cy) = tri
    d1 = _tri_sign(x, y, ax, ay, bx, by)
    d2 = _tri_sign(x, y, bx, by, cx, cy)
    d3 = _tri_sign(x, y, cx, cy, ax, ay)
    neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
    pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
    return not (neg and pos)


def shrink_triangle(tri, factor):
    """Scale a triangle toward its centroid by `factor` (0..1)."""
    cx = (tri[0][0] + tri[1][0] + tri[2][0]) / 3.0
    cy = (tri[0][1] + tri[1][1] + tri[2][1]) / 3.0
    return tuple(
        (cx + (px - cx) * factor, cy + (py - cy) * factor)
        for (px, py) in tri
    )


def seg_dist(x, y, ax, ay, bx, by):
    """Distance from point (x, y) to segment a-b."""
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if length2 == 0.0:
        return math.hypot(x - ax, y - ay)
    t = ((x - ax) * dx + (y - ay) * dy) / length2
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return math.hypot(x - (ax + t * dx), y - (ay + t * dy))


def arc_hit(x, y, cx, cy, r, width, a0_deg, a1_deg):
    """True if (x, y) lies on a circular arc of radius r around (cx, cy).

    Angles are in degrees, measured with atan2(dy, dx) where +y is down,
    so 0..180 degrees is the lower half of the circle.
    """
    d = math.hypot(x - cx, y - cy)
    if abs(d - r) > width:
        return False
    ang = math.degrees(math.atan2(y - cy, x - cx))
    if ang < 0.0:
        ang += 360.0
    return a0_deg <= ang <= a1_deg


# ---------------------------------------------------------------- PNG writer


def write_png(path, width, height, rgb_rows):
    """Write RGB rows (bytes per row) as a plain PNG, filter 0."""
    def chunk(tag, data):
        out = struct.pack(">I", len(data)) + tag + data
        out += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return out

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = bytearray()
    for row in rgb_rows:
        raw.append(0)          # filter type: None
        raw += row
    idat = zlib.compress(bytes(raw), 9)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", ihdr)
    png += chunk(b"IDAT", idat)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)

# ---------------------------------------------------------------- rendering

# Pre-shrunk inner-ear triangles (pink inside, deeper pink core).
EAR_L_IN = shrink_triangle(EAR_L, 0.58)
EAR_R_IN = shrink_triangle(EAR_R, 0.58)
EAR_L_CORE = shrink_triangle(EAR_L, 0.30)
EAR_R_CORE = shrink_triangle(EAR_R, 0.30)

# Faint background bokeh dots: (cx, cy, r, alpha).
BOKEH_DOTS = (
    (140.0, 150.0, 92.0, 0.55),
    (762.0, 118.0, 68.0, 0.50),
    (806.0, 716.0, 104.0, 0.45),
    (96.0, 640.0, 58.0, 0.45),
    (660.0, 60.0, 40.0, 0.45),
)

# Forehead tabby stripes: (cx, cy, rx, ry, angle_deg).
STRIPES = (
    (388.0, 208.0, 15.0, 44.0, -20.0),
    (448.0, 188.0, 16.0, 48.0, 0.0),
    (508.0, 208.0, 15.0, 44.0, 20.0),
)

# Whiskers: (x1, y1, x2, y2) from muzzle edge outward.
WHISKERS = (
    (330.0, 520.0, 178.0, 498.0),
    (330.0, 545.0, 182.0, 550.0),
    (336.0, 570.0, 194.0, 602.0),
    (566.0, 520.0, 718.0, 498.0),
    (566.0, 545.0, 714.0, 550.0),
    (560.0, 570.0, 702.0, 602.0),
)


def blanket_top_y(x):
    """Wavy top edge of the blanket, so the fold looks soft."""
    return 655.0 + 14.0 * math.sin(x * 2.0 * math.pi / 150.0)


def pixel_color(x, y):
    """Colour of one pixel, painted back-to-front."""
    # --- warm cream background + soft vignette -------------------------
    r = (x - CX) / 640.0
    s = (y - 430.0) / 640.0
    dist_c = math.sqrt(r * r + s * s)
    vig = 1.0 - 0.14 * smoothstep(0.55, 1.05, dist_c)
    col = (
        int(lerp(CREAM_BG_DEEP[0], CREAM_BG[0], vig)),
        int(lerp(CREAM_BG_DEEP[1], CREAM_BG[1], vig)),
        int(lerp(CREAM_BG_DEEP[2], CREAM_BG[2], vig)),
    )

    # --- faint bokeh dots ----------------------------------------------
    for (bx, by, br, alpha) in BOKEH_DOTS:
        dx, dy = x - bx, y - by
        if dx * dx + dy * dy <= br * br:
            edge = smoothstep(1.0, 0.55, math.sqrt(dx * dx + dy * dy) / br)
            col = blend(col, BOKEH, alpha * edge * 0.55)

    # --- knitted blanket (bottom of frame) -----------------------------
    top = blanket_top_y(x)
    if y >= top:
        depth = y - top
        # diagonal knit stripes
        band = int((x * 0.35 + y) // 26) % 2
        col = BLANKET_A if band == 0 else BLANKET_B
        # dashed stitch lines every 52 px
        if int(y) % 52 < 3 and (int(x) // 18) % 2 == 0:
            col = blend(col, STITCH, 0.85)
        # lighter folded edge at the very top of the blanket
        if depth < 16.0:
            col = blend(col, BLANKET_FOLD, 0.9 - depth / 16.0 * 0.4)
        # soft shadow where the head rests on the blanket
        dh = math.hypot(x - CX, y - HEAD_CY)
        if HEAD_R <= dh <= HEAD_R + 42.0:
            col = blend(col, (120, 60, 44), 0.20 * (1.0 - (dh - HEAD_R) / 42.0))

    # --- ears (behind the head circle) ---------------------------------
    in_ear_l = in_triangle(x, y, EAR_L)
    in_ear_r = in_triangle(x, y, EAR_R)
    if in_ear_l or in_ear_r:
        col = FUR
        inner = EAR_L_IN if in_ear_l else EAR_R_IN
        core = EAR_L_CORE if in_ear_l else EAR_R_CORE
        if in_triangle(x, y, core):
            col = EAR_INNER_DEEP
        elif in_triangle(x, y, inner):
            col = EAR_INNER

    # --- head ------------------------------------------------------------
    dh = math.hypot(x - CX, y - HEAD_CY)
    if dh <= HEAD_R:
        col = FUR
        # cheek shading: slightly deeper fur toward the lower sides
        side = abs(x - CX) / HEAD_R
        low = clamp((y - HEAD_CY) / HEAD_R, 0.0, 1.0)
        if side > 0.55 and low > 0.25:
            col = blend(col, FUR_DARK, 0.10 * side * low)
        # forehead tabby stripes
        for (sx, sy, srx, sry, ang) in STRIPES:
            if in_rot_ellipse(x, y, sx, sy, srx, sry, ang):
                col = blend(col, FUR_DARK, 0.75)
        # light fur tuft highlight on the forehead (subtle, never a patch)
        if in_ellipse(x, y, CX, 238.0, 66.0, 24.0):
            col = blend(col, FUR_LIGHT, 0.18)

        # --- muzzle: two cream cheeks + chin ---------------------------
        if (in_ellipse(x, y, 398.0, 548.0, 80.0, 58.0)
                or in_ellipse(x, y, 498.0, 548.0, 80.0, 58.0)
                or in_ellipse(x, y, CX, 596.0, 46.0, 26.0)):
            col = MUZZLE

        # --- blush ------------------------------------------------------
        if in_ellipse(x, y, 272.0, 545.0, 46.0, 26.0):
            col = blend(col, BLUSH, 0.55)
        if in_ellipse(x, y, 624.0, 545.0, 46.0, 26.0):
            col = blend(col, BLUSH, 0.55)

        # --- eyes: white, amber iris, pupil, sparkle -------------------
        for (ex, ey) in (EYE_L, EYE_R):
            if in_ellipse(x, y, ex, ey, EYE_RX, EYE_RY):
                col = EYE_WHITE
                d_iris = math.hypot(x - ex, y - ey)
                if d_iris <= IRIS_R:
                    # iris: darker rim, warmer centre
                    rim = smoothstep(IRIS_R, IRIS_R - 10.0, d_iris)
                    col = blend(IRIS_DARK, IRIS, 0.35 + 0.65 * rim)
                    if d_iris <= PUPIL_R:
                        col = PUPIL
                    # big sparkle highlight, upper-left of the iris
                    if in_ellipse(x, y, ex - 15.0, ey - 18.0, 15.0, 15.0):
                        col = HIGHLIGHT
                    elif in_ellipse(x, y, ex + 13.0, ey + 15.0, 6.0, 6.0):
                        col = HIGHLIGHT

        # --- nose: pink triangle with a rounded top ---------------------
        if (in_triangle(x, y, ((424.0, 514.0), (472.0, 514.0), (448.0, 542.0)))
                or in_ellipse(x, y, CX, 516.0, 24.0, 10.0)):
            col = NOSE

        # --- mouth: little "w" made of two arcs -------------------------
        if (arc_hit(x, y, 421.0, 548.0, 23.0, 2.6, 15.0, 165.0)
                or arc_hit(x, y, 475.0, 548.0, 23.0, 2.6, 15.0, 165.0)):
            col = MOUTH

        # --- whiskers ----------------------------------------------------
        for (ax, ay, bx, by) in WHISKERS:
            if seg_dist(x, y, ax, ay, bx, by) < 2.2:
                col = blend(col, WHISKER, 0.9)

        # --- deterministic fur speckle -----------------------------------
        n = hash01(x, y)
        if n < 0.5:
            speck = int((n - 0.25) * 40.0)  # -10 .. +10
            col = (
                clamp(col[0] + speck, 0, 255),
                clamp(col[1] + speck, 0, 255),
                clamp(col[2] + speck, 0, 255),
            )

    return col


def render():
    """Render the whole picture into a list of RGB byte rows."""
    rows = []
    for y in range(H):
        row = bytearray()
        for x in range(W):
            r, g, b = pixel_color(x, y)
            row += bytes((r, g, b))
        rows.append(bytes(row))
    return rows

# ---------------------------------------------------------------- main + gate


def check_png(path):
    """Validate the written PNG: signature, size, dimensions, IHDR."""
    import hashlib

    with open(path, "rb") as f:
        data = f.read()
    assert len(data) > 0, "empty file"
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "bad PNG signature"
    assert len(data) <= 1024 * 1024, "PNG over 1 MiB: %d bytes" % len(data)
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (W, H), "bad dimensions: %dx%d" % (width, height)
    assert data[24] == 8, "bad bit depth"
    assert data[25] == 2, "bad colour type (want RGB)"
    digest = hashlib.sha256(data).hexdigest()
    return len(data), (width, height), digest


def main():
    out_dir = os.environ.get("OUTPUT_DIR", "/output")
    # Only ever create the output directory itself (never chmod/rm it).
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "entry.png")

    rows = render()
    size = write_png(out_path, W, H, rows)
    nbytes, (w, h), digest = check_png(out_path)
    assert nbytes == size, "size mismatch after write"

    print("wrote %s" % out_path)
    print("size: %d bytes (limit 1048576)" % nbytes)
    print("dimensions: %dx%d" % (w, h))
    print("sha256: %s" % digest)
    print("gate: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
