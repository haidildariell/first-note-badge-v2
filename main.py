#!/usr/bin/env python3
"""FIRST NOTE: Badge Presentation Sprint - Detail Passport render (v2).

Pure Python 3.13 stdlib only. No PIL, no network, no external files.
Writes one 1024x1024 PNG to /output/entry.png (or argv[1]).
Deterministic: identical bytes on every run.

v2 is a Best-Version Evolution of v1 (same structure, concept and layout):
  P1 stamp dominance - seal radius 170 -> 185, outer ring thick 5 -> 7,
     added second stamp border ring (r=197) + ink-speckle texture, arc
     text 28 -> 32 on a tighter radius (162) so glyphs clear the ring,
     centre note 56 -> 66.
  P2 legibility - name 70 -> 72, Pass number 72 -> 76, melody note names
     32 -> 30 but re-spaced with footer breathing room, label sizes raised,
  P3 badge as subject - seal moved to optical centre of the top half and
     enlarged so it owns the canvas; side decorations slimmed down.
  P4 framing + care - tighter vertical rhythm (seal/bar/rows re-spaced to a
     4px grid), diamond ornaments flanking the DETAIL PASSPORT title,
     DAY 1 chip thickened, footer re-aligned.

Rendered identity (unchanged from v1): name Haidil Dariell
(@haidildariell), Prelude Pass No 047, melody C E G A G E D C composed
in-program. No on-chain registration is performed or implied.
"""

import math
import struct
import sys
import zlib
from binascii import crc32

W = H = 1024

# ---------------------------------------------------------------- palette
NAVY_TOP = (14, 21, 46)
NAVY_BOT = (8, 13, 30)
NAVY_PANEL = (24, 30, 58)
GOLD = (232, 194, 104)
GOLD_BRIGHT = (247, 222, 144)
GOLD_MED = (201, 164, 82)
GOLD_DIM = (150, 118, 58)
GOLD_DEEP = (96, 72, 28)
CREAM = (246, 242, 230)
MUTED = (172, 182, 208)
FAINT_LINE = (88, 96, 130)

# ---------------------------------------------------------------- canvas
DISK_CACHE = {}


def disk_offsets(r):
    """Integer (dx, dy) offsets inside a disc of radius r."""
    if r in DISK_CACHE:
        return DISK_CACHE[r]
    pts = []
    ri = int(math.ceil(r))
    for dy in range(-ri, ri + 1):
        for dx in range(-ri, ri + 1):
            if dx * dx + dy * dy <= r * r + 0.01:
                pts.append((dx, dy))
    DISK_CACHE[r] = pts
    return pts


class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)

    def fill_vertical_gradient(self, top, bot):
        w, h = self.w, self.h
        for y in range(h):
            t = y / max(1, h - 1)
            r = int(top[0] + (bot[0] - top[0]) * t)
            g = int(top[1] + (bot[1] - top[1]) * t)
            b = int(top[2] + (bot[2] - top[2]) * t)
            row = bytes((r, g, b)) * w
            off = y * w * 3
            self.px[off:off + w * 3] = row

    def set(self, x, y, color, alpha=1.0):
        xi, yi = int(x), int(y)
        if 0 <= xi < self.w and 0 <= yi < self.h:
            off = (yi * self.w + xi) * 3
            if alpha >= 1.0:
                self.px[off] = color[0]
                self.px[off + 1] = color[1]
                self.px[off + 2] = color[2]
            else:
                self.px[off] = int(self.px[off] + (color[0] - self.px[off]) * alpha)
                self.px[off + 1] = int(self.px[off + 1] + (color[1] - self.px[off + 1]) * alpha)
                self.px[off + 2] = int(self.px[off + 2] + (color[2] - self.px[off + 2]) * alpha)

    def disc(self, cx, cy, r, color, alpha=1.0):
        for dx, dy in disk_offsets(r):
            self.set(cx + dx, cy + dy, color, alpha)

    def hline(self, x0, x1, y, color, thick=1, alpha=1.0):
        y0 = int(y - thick / 2)
        y1 = int(y + thick / 2)
        for yy in range(max(0, y0), min(self.h, y1 + 1)):
            for xx in range(max(0, int(x0)), min(self.w, int(x1) + 1)):
                self.set(xx, yy, color, alpha)

    def vline(self, x, y0, y1, color, thick=1, alpha=1.0):
        x0 = int(x - thick / 2)
        x1 = int(x + thick / 2)
        for xx in range(max(0, x0), min(self.w, x1 + 1)):
            for yy in range(max(0, int(y0)), min(self.h, int(y1) + 1)):
                self.set(xx, yy, color, alpha)

    def rect(self, x0, y0, x1, y1, color, alpha=1.0):
        for yy in range(max(0, int(y0)), min(self.h, int(y1) + 1)):
            off = (yy * self.w + max(0, int(x0))) * 3
            n = max(0, min(self.w, int(x1) + 1) - max(0, int(x0)))
            if n <= 0:
                continue
            if alpha >= 1.0:
                self.px[off:off + n * 3] = bytes(color) * n
            else:
                for xx in range(max(0, int(x0)), min(self.w, int(x1) + 1)):
                    self.set(xx, yy, color, alpha)

    def rect_outline(self, x0, y0, x1, y1, color, thick=1):
        self.rect(x0, y0, x1, y0 + thick - 1, color)
        self.rect(x0, y1 - thick + 1, x1, y1, color)
        self.rect(x0, y0, x0 + thick - 1, y1, color)
        self.rect(x1 - thick + 1, y0, x1, y1, color)

    def line(self, x0, y0, x1, y1, color, thick=1.0, alpha=1.0):
        """Thick line via disc sampling along the segment."""
        r = thick / 2.0
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 0.5:
            self.disc(x0, y0, r, color, alpha)
            return
        step = max(0.6, r * 0.75)
        n = int(length / step) + 1
        for i in range(n + 1):
            t = i / n
            self.disc(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, color, alpha)

    def polyline(self, pts, color, thick=1.0, alpha=1.0):
        for a, b in zip(pts, pts[1:]):
            self.line(a[0], a[1], b[0], b[1], color, thick, alpha)

    def circle_outline(self, cx, cy, radius, color, thick=1.0, alpha=1.0):
        r = thick / 2.0
        step = max(0.5, r * 0.7)
        n = max(24, int(2 * math.pi * radius / step))
        for i in range(n + 1):
            a = 2 * math.pi * i / n
            self.disc(cx + radius * math.cos(a), cy + radius * math.sin(a),
                      r, color, alpha)

    def ellipse_fill(self, cx, cy, rx, ry, color, rot_deg=0.0, alpha=1.0):
        rot = math.radians(rot_deg)
        co, si = math.cos(rot), math.sin(rot)
        x0 = int(cx - rx - 2)
        x1 = int(cx + rx + 2)
        y0 = int(cy - ry - 2)
        y1 = int(cy + ry + 2)
        for yy in range(max(0, y0), min(self.h, y1 + 1)):
            for xx in range(max(0, x0), min(self.w, x1 + 1)):
                dx, dy = xx - cx, yy - cy
                lx = dx * co + dy * si
                ly = -dx * si + dy * co
                if (lx / rx) ** 2 + (ly / ry) ** 2 <= 1.0:
                    self.set(xx, yy, color, alpha)

    def polygon_fill(self, pts, color, alpha=1.0):
        """Scanline fill for a simple polygon (list of (x, y))."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h - 1, int(math.ceil(max(ys))))
        edges = []
        n = len(pts)
        for i in range(n):
            x0, y0e = pts[i]
            x1, y1e = pts[(i + 1) % n]
            if y0e == y1e:
                continue
            edges.append((x0, y0e, x1, y1e))
        for yy in range(y0, y1 + 1):
            xs = []
            yc = yy + 0.5
            for x0, y0e, x1, y1e in edges:
                if (y0e <= yc < y1e) or (y1e <= yc < y0e):
                    t = (yc - y0e) / (y1e - y0e)
                    xs.append(x0 + (x1 - x0) * t)
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                for xx in range(max(0, int(math.ceil(xs[i]))),
                                min(self.w, int(math.floor(xs[i + 1])) + 1)):
                    self.set(xx, yy, color, alpha)

    def radial_glow(self, cx, cy, radius, color, peak_alpha):
        """Soft radial glow, alpha fading linearly to 0 at radius."""
        x0 = max(0, int(cx - radius))
        x1 = min(self.w - 1, int(cx + radius))
        y0 = max(0, int(cy - radius))
        y1 = min(self.h - 1, int(cy + radius))
        for yy in range(y0, y1 + 1):
            for xx in range(x0, x1 + 1):
                d = math.hypot(xx - cx, yy - cy)
                if d < radius:
                    a = peak_alpha * (1.0 - d / radius)
                    self.set(xx, yy, color, a)


# ------------------------------------------------------- stroke font
# Glyphs as polylines in a 6-wide x 13-tall grid. Baseline y=10,
# cap top y=0, x-height 3..10, descenders down to y=13.
GLYPHS = {
    'A': [[(0, 10), (3, 0), (6, 10)], [(1.6, 6.5), (4.4, 6.5)]],
    'B': [[(0, 0), (0, 10)], [(0, 0), (3.8, 0), (5.2, 1.5), (5.2, 3.2), (3.8, 4.6), (0, 4.6)],
          [(0, 4.6), (4.2, 4.6), (5.6, 6), (5.6, 8), (4.2, 10), (0, 10)]],
    'C': [[(5.6, 2), (4, 0), (2, 0), (0, 2), (0, 8), (2, 10), (4, 10), (5.6, 8)]],
    'D': [[(0, 0), (0, 10)], [(0, 0), (3.8, 0), (6, 2.2), (6, 7.8), (3.8, 10), (0, 10)]],
    'E': [[(0, 0), (0, 10)], [(0, 0), (5.2, 0)], [(0, 5), (4.2, 5)], [(0, 10), (5.2, 10)]],
    'F': [[(0, 0), (0, 10)], [(0, 0), (5.2, 0)], [(0, 5), (4.2, 5)]],
    'G': [[(5.6, 2), (4, 0), (2, 0), (0, 2), (0, 8), (2, 10), (4, 10), (6, 8), (6, 5), (3.4, 5)]],
    'H': [[(0, 0), (0, 10)], [(6, 0), (6, 10)], [(0, 5), (6, 5)]],
    'I': [[(3, 0), (3, 10)], [(1, 0), (5, 0)], [(1, 10), (5, 10)]],
    'J': [[(5.4, 0), (5.4, 7.5), (4.4, 10), (2, 10), (1, 8.5)]],
    'K': [[(0, 0), (0, 10)], [(5.4, 0), (0.8, 5.4)], [(5.4, 10), (1.8, 5.4)]],
    'L': [[(0, 0), (0, 10)], [(0, 10), (5.6, 10)]],
    'M': [[(0, 10), (0, 0), (3, 6.5), (6, 0), (6, 10)]],
    'N': [[(0, 10), (0, 0), (6, 10), (6, 0)]],
    'O': [[(2, 0), (4, 0), (6, 2), (6, 8), (4, 10), (2, 10), (0, 8), (0, 2), (2, 0)]],
    'P': [[(0, 0), (0, 10)], [(0, 0), (4, 0), (6, 1.8), (6, 3.6), (4, 5.2), (0, 5.2)]],
    'Q': [[(2, 0), (4, 0), (6, 2), (6, 8), (4, 10), (2, 10), (0, 8), (0, 2), (2, 0)],
          [(3.4, 7), (6, 10)]],
    'R': [[(0, 0), (0, 10)], [(0, 0), (4, 0), (6, 1.8), (6, 3.6), (4, 5.2), (0, 5.2)],
          [(3.2, 5.2), (6, 10)]],
    'S': [[(5.6, 2), (4.2, 0), (2, 0), (0.8, 1.2), (0.8, 3.2), (2, 4.6), (4, 5.4),
           (5.2, 6.8), (5.2, 8.8), (4, 10), (2, 10), (0.4, 8.6)]],
    'T': [[(0, 0), (6, 0)], [(3, 0), (3, 10)]],
    'U': [[(0, 0), (0, 8), (1.2, 10), (4.8, 10), (6, 8), (6, 0)]],
    'V': [[(0, 0), (3, 10), (6, 0)]],
    'W': [[(0, 0), (1.5, 10), (3, 5), (4.5, 10), (6, 0)]],
    'X': [[(0, 0), (6, 10)], [(6, 0), (0, 10)]],
    'Y': [[(0, 0), (3, 5), (6, 0)], [(3, 5), (3, 10)]],
    'Z': [[(0, 0), (6, 0), (0, 10), (6, 10)]],
    'a': [[(2, 3), (4, 3), (5.2, 4.4), (5.2, 8.4), (4, 10), (2, 10), (0.8, 8.6),
           (0.8, 4.6), (2, 3)], [(5.2, 3), (5.2, 10)]],
    'b': [[(1, 0), (1, 10)], [(1, 6.8), (2, 3), (4, 3), (5.4, 4.6), (5.4, 7.6),
           (4, 10), (2, 10), (1, 8)]],
    'c': [[(5.2, 4.6), (4, 3), (2, 3), (0.8, 4.6), (0.8, 8), (2, 10), (4, 10), (5.2, 8.4)]],
    'd': [[(5, 0), (5, 10)], [(5, 6.8), (4, 3), (2, 3), (0.6, 4.6), (0.6, 7.6),
           (2, 10), (4, 10), (5, 8)]],
    'e': [[(5.2, 8.4), (4, 10), (2, 10), (0.8, 8), (0.8, 5), (2, 3), (4, 3),
           (5.2, 4.6), (5.2, 6), (0.8, 6)]],
    'f': [[(3.6, 0), (2, 0.6), (1.2, 2.2), (1.2, 10)], [(0.4, 4), (3.8, 4)]],
    'g': [[(2, 3), (4, 3), (5.2, 4.4), (5.2, 8.4), (4, 10), (2, 10), (0.8, 8.6),
           (0.8, 4.6), (2, 3)], [(5.2, 8), (5.2, 11.8), (4, 13), (2, 13), (0.8, 11.8)]],
    'h': [[(1, 0), (1, 10)], [(1, 5.2), (2.2, 3), (4, 3), (5.4, 4.6), (5.4, 10)]],
    'i': [[(3, 3), (3, 10)], [(2.6, 0.6), (3.4, 0.6), (3.4, 1.4), (2.6, 1.4), (2.6, 0.6)]],
    'j': [[(4, 3), (4, 11), (3, 13), (1.6, 13), (0.8, 11.8)],
          [(3.6, 0.6), (4.4, 0.6), (4.4, 1.4), (3.6, 1.4), (3.6, 0.6)]],
    'k': [[(1, 0), (1, 10)], [(4.8, 3), (1.4, 6.6)], [(5.2, 10), (2, 6.6)]],
    'l': [[(2.6, 0), (2.6, 9), (3.6, 10)]],
    'm': [[(1, 10), (1, 4.2), (2, 3), (3, 4.6)], [(3, 4.6), (3, 10)],
          [(3, 4.6), (4, 3), (5, 3), (5.4, 4.2), (5.4, 10)]],
    'n': [[(1, 10), (1, 3.4), (2, 3), (4, 3), (5.2, 4.4), (5.2, 10)]],
    'o': [[(2, 3), (4, 3), (5.2, 4.4), (5.2, 8), (4, 10), (2, 10), (0.8, 8),
           (0.8, 4.6), (2, 3)]],
    'p': [[(1, 3), (1, 13)], [(1, 6.8), (2, 3), (4, 3), (5.4, 4.6), (5.4, 7.6),
           (4, 10), (2, 10), (1, 8)]],
    'q': [[(5, 3), (5, 13)], [(5, 6.8), (4, 3), (2, 3), (0.6, 4.6), (0.6, 7.6),
           (2, 10), (4, 10), (5, 8)]],
    'r': [[(1, 10), (1, 3)], [(1, 5.4), (2.2, 3), (4, 3), (5, 4)]],
    's': [[(5.2, 4.6), (4, 3), (2, 3), (0.8, 4), (0.8, 5.8), (2, 7), (4, 7),
           (5.2, 8), (5.2, 9.4), (4, 10), (2, 10), (0.8, 8.6)]],
    't': [[(3, 0), (3, 9), (4, 10)], [(1, 3.6), (5, 3.6)]],
    'u': [[(1, 3), (1, 8), (2, 10), (4, 10), (5, 10), (5, 3)]],
    'v': [[(1, 3), (3, 10), (5, 3)]],
    'w': [[(1, 3), (2, 10), (3, 6), (4, 10), (5, 3)]],
    'x': [[(1, 3), (5, 10)], [(5, 3), (1, 10)]],
    'y': [[(1, 3), (3, 8), (5, 3)], [(3, 8), (3, 12), (2, 13), (0.8, 12.4)]],
    'z': [[(1, 3), (5, 3), (1, 10), (5, 10)]],
    '0': [[(2, 0), (4, 0), (6, 2), (6, 8), (4, 10), (2, 10), (0, 8), (0, 2), (2, 0)]],
    '1': [[(2.2, 1.4), (3.6, 0), (3.6, 10)], [(1.2, 10), (5.4, 10)]],
    '2': [[(1, 2.2), (2, 0), (4.2, 0), (5.4, 1.8), (5.4, 4), (1, 10), (5.6, 10)]],
    '3': [[(1, 1.2), (2.6, 0), (4.4, 0), (5.6, 1.6), (4.6, 4.2), (5.6, 5.8),
           (5.6, 8.2), (4.2, 10), (2.4, 10), (1, 8.6)]],
    '4': [[(5, 0), (5, 10)], [(0.4, 7), (5.6, 7)], [(4.4, 0), (0.4, 7)]],
    '5': [[(5.6, 0), (1, 0), (1, 4.4), (3, 4.4), (5, 5.6), (5.6, 8), (4.4, 10),
           (2, 10), (0.8, 8.4)]],
    '6': [[(5, 2), (4, 0.4), (2, 0), (0.8, 2), (0.4, 6), (1, 9), (3, 10), (5, 9),
           (5.6, 7), (5, 5), (3.4, 4), (1.4, 5)]],
    '7': [[(0.6, 0), (5.6, 0), (2.8, 10)]],
    '8': [[(2, 0), (4, 0), (5.4, 1.6), (5.4, 3.6), (4, 5.4), (2, 5.4), (0.6, 3.6),
           (0.6, 1.6), (2, 0)],
          [(2, 5.4), (4, 5.4), (5.6, 7), (5.6, 8.6), (4.2, 10), (1.8, 10),
           (0.4, 8.6), (0.4, 7), (2, 5.4)]],
    '9': [[(1, 8), (2, 10), (4, 10), (5.2, 8), (5.6, 4), (5, 1), (3, 0), (1, 1),
           (0.4, 3), (1, 5.2), (2.6, 6), (4.6, 5)]],
    '.': [[(2.2, 9), (3.8, 9), (3.8, 10.4), (2.2, 10.4), (2.2, 9)]],
    ':': [[(2.2, 2.8), (3.8, 2.8), (3.8, 4.4), (2.2, 4.4), (2.2, 2.8)],
          [(2.2, 7.6), (3.8, 7.6), (3.8, 9.2), (2.2, 9.2), (2.2, 7.6)]],
    '(': [[(4.4, 0), (2.6, 1.2), (1.8, 5), (2.6, 8.8), (4.4, 10)]],
    ')': [[(1.6, 0), (3.4, 1.2), (4.2, 5), (3.4, 8.8), (1.6, 10)]],
    '-': [[(1, 5), (5, 5)]],
    '/': [[(5, 10), (1, 0)]],
    '№': [[(0, 10), (0, 0), (3.6, 10), (3.6, 0)],
          [(4.4, 0.4), (5.4, 0.4), (6, 1.4), (6, 2.6), (5.4, 3.4), (4.4, 3.4),
           (4, 2.4), (4, 1.4), (4.4, 0.4)],
          [(0, 12.4), (6, 12.4)]],
}

ADV = {
    'I': 4.6, 'i': 3.4, 'j': 3.6, 'l': 3.4, '.': 3.4, ':': 3.6, '(': 3.8,
    ')': 3.8, ' ': 3.6, '-': 4.6, '/': 4.6, '1': 4.6, 'f': 3.8, 'r': 4.4,
    't': 4.2, '№': 7.2,
}
DEFAULT_ADV = 7.0


def text_width(text, size):
    scale = size / 10.0
    return sum(ADV.get(ch, DEFAULT_ADV) * scale for ch in text)


def draw_glyph(cv, ch, cx, cy, size, color, angle_deg=0.0):
    """Draw glyph centred at (cx, cy); glyph box centre is (3, 5) in grid."""
    if ch == ' ':
        return
    strokes = GLYPHS.get(ch)
    if strokes is None:
        return
    scale = size / 10.0
    thick = max(1.6, size * 0.115)
    ang = math.radians(angle_deg)
    co, si = math.cos(ang), math.sin(ang)
    for poly in strokes:
        pts = []
        for gx, gy in poly:
            lx = (gx - 3.0) * scale
            ly = (gy - 5.0) * scale
            rx = lx * co - ly * si
            ry = lx * si + ly * co
            pts.append((cx + rx, cy + ry))
        cv.polyline(pts, color, thick)


def draw_dot(cv, cx, cy, size, color):
    cv.disc(cx, cy, max(1.5, size * 0.16), color)


def draw_text(cv, text, x, baseline_y, size, color, align='left', tracking=0.0):
    """Draw text; x is left (align left) or centre (align center)."""
    scale = size / 10.0
    total = text_width(text, size) + tracking * max(0, len(text) - 1)
    if align == 'center':
        cursor = x - total / 2.0
    elif align == 'right':
        cursor = x - total
    else:
        cursor = x
    cy = baseline_y - 5.0 * scale  # glyph centre y from baseline
    for ch in text:
        if ch == '•':
            draw_dot(cv, cursor + ADV.get('•', 3.6) * scale / 2, cy, size, color)
        else:
            draw_glyph(cv, ch, cursor + ADV.get(ch, DEFAULT_ADV) * scale / 2,
                       cy, size, color)
        cursor += ADV.get(ch, DEFAULT_ADV) * scale + tracking


def draw_arc_text(cv, text, cx, cy, radius, size, color, center_deg,
                  flip=False, tracking=0.0):
    """Text along a circle. center_deg: 0 = top, clockwise positive.
    flip=True for the bottom arc so letters read upright from outside."""
    scale = size / 10.0
    advs = [ADV.get(ch, DEFAULT_ADV) * scale for ch in text]
    total_px = sum(advs) + tracking * max(0, len(text) - 1)
    total_rad = total_px / radius
    if flip:
        a = math.radians(center_deg) + total_rad / 2.0
        step_sign = -1.0
    else:
        a = math.radians(center_deg) - total_rad / 2.0
        step_sign = 1.0
    for ch, wpx in zip(text, advs):
        ang = a + step_sign * (wpx / 2.0) / radius
        px = cx + radius * math.sin(ang)
        py = cy - radius * math.cos(ang)
        rot = math.degrees(ang)
        if flip:
            rot += 180.0
        if ch == '•':
            draw_dot(cv, px, py, size, color)
        else:
            draw_glyph(cv, ch, px, py, size, color, angle_deg=rot)
        a += step_sign * (wpx / radius + tracking / radius)


# ------------------------------------------------------- music drawing
def draw_eighth_note(cv, cx, cy, size, color, flag=True):
    """Eighth note: tilted ellipse head, stem up, curved flag.
    (cx, cy) = centre of the note head. size = head width."""
    rx = size / 2.0
    ry = size * 0.36
    cv.ellipse_fill(cx, cy, rx, ry, color, rot_deg=-18)
    stem_x = cx + rx * 0.82
    stem_top = cy - size * 2.1
    cv.line(stem_x, cy - ry * 0.4, stem_x, stem_top, color, thick=max(2.0, size * 0.09))
    if flag:
        p0 = (stem_x, stem_top)
        p1 = (stem_x + size * 0.85, stem_top + size * 0.35)
        p2 = (stem_x + size * 0.55, stem_top + size * 1.05)
        pts = []
        for i in range(17):
            t = i / 16.0
            bx = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            by = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
            pts.append((bx, by))
        cv.polyline(pts, color, thick=max(2.0, size * 0.10))


def draw_beamed_note(cv, cx, cy, beam_y, color, head_w=26.0):
    """Note head + stem up to a shared horizontal beam."""
    rx = head_w / 2.0
    ry = head_w * 0.36
    cv.ellipse_fill(cx, cy, rx, ry, color, rot_deg=-18)
    stem_x = cx + rx * 0.82
    cv.line(stem_x, cy - ry * 0.4, stem_x, beam_y, color,
            thick=max(2.5, head_w * 0.11))


def draw_diamond(cv, cx, cy, r, color):
    """Small filled diamond ornament (care detail, P4)."""
    cv.polygon_fill([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)],
                    color)


# ------------------------------------------------------- png writer
def write_png(cv, path):
    raw = bytearray()
    stride = cv.w * 3
    for y in range(cv.h):
        raw.append(0)  # filter: none
        off = y * stride
        raw += cv.px[off:off + stride]
    comp = zlib.compress(bytes(raw), 9)

    def chunk(kind, data):
        c = struct.pack('>I', len(data)) + kind + data
        return c + struct.pack('>I', crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack('>IIBBBBB', cv.w, cv.h, 8, 2, 0, 0, 0)
    png = b'\x89PNG\r\n\x1a\n'
    png += chunk(b'IHDR', ihdr)
    png += chunk(b'IDAT', comp)
    png += chunk(b'IEND', b'')
    with open(path, 'wb') as f:
        f.write(png)
    return len(png)


# ------------------------------------------------------- composition
def build():
    cv = Canvas(W, H)
    cv.fill_vertical_gradient(NAVY_TOP, NAVY_BOT)

    # soft gold glow behind the seal (wider, matches the bigger seal)
    cv.radial_glow(512, 228, 330, GOLD, 0.11)

    # ---- gold frame: outer + inner, corner ornaments
    cv.rect_outline(18, 18, 1005, 1005, GOLD, 3)
    cv.rect_outline(32, 32, 991, 991, GOLD_DIM, 1)
    for (ox, oy, sx, sy) in [(44, 44, 1, 1), (979, 44, -1, 1),
                             (44, 979, 1, -1), (979, 979, -1, -1)]:
        cv.line(ox, oy, ox + 26 * sx, oy, GOLD, 2)
        cv.line(ox, oy, ox, oy + 26 * sy, GOLD, 2)

    # ---- FIRST NOTE seal, enlarged and stamp-like (P1 + P3)
    # Double stamp border: outer ring r=197 + main ring r=185 (thick 7),
    # inner ring r=162, ink-speckle dots between the two outer rings.
    scx, scy = 512, 228
    cv.circle_outline(scx, scy, 197, GOLD_DIM, 3)
    cv.circle_outline(scx, scy, 185, GOLD, 7)
    cv.circle_outline(scx, scy, 162, GOLD_MED, 2)
    # faint inner disc to lift the seal off the background
    cv.ellipse_fill(scx, scy, 160, 160, NAVY_PANEL, alpha=0.55)
    cv.circle_outline(scx, scy, 160, GOLD_DIM, 1)
    # deterministic ink speckles on the stamp border (hash from angle)
    for i in range(28):
        ang = 2 * math.pi * i / 28.0
        rr = 191 + 3.0 * math.sin(i * 12.9898) * math.cos(i * 4.1414)
        sx = scx + rr * math.cos(ang)
        sy = scy + rr * math.sin(ang)
        cv.disc(sx, sy, 2.2, GOLD, alpha=0.5)
    # separator dots between top and bottom arc text
    draw_dot(cv, scx - 174, scy, 22, GOLD)
    draw_dot(cv, scx + 174, scy, 22, GOLD)
    # circular text: bigger top arc (32) + bottom arc (19), wider tracking.
    # Arc radius 162 keeps every glyph clear of the thick main ring
    # (ring inner edge 181.5; glyph outer edge 162 + 16 = 178).
    draw_arc_text(cv, "FIRST NOTE", scx, scy, 162, 32, GOLD_BRIGHT, 0,
                  tracking=1.5)
    draw_arc_text(cv, "SOUNDCHECK • DAY 1", scx, scy, 162, 19, GOLD,
                  180, flip=True, tracking=1.0)
    # bigger eighth note in the middle of the seal
    draw_eighth_note(cv, scx - 6, 244, 66, GOLD_BRIGHT)
    # straight small line under the note, inside the seal
    draw_text(cv, "SYMPHONY PRELUDE", scx, 324, 19, GOLD_MED, align='center',
              tracking=1.5)

    # ---- DETAIL PASSPORT bar (re-spaced down to fit the bigger seal)
    cv.rect(72, 428, 951, 488, (30, 24, 8))
    cv.rect_outline(72, 428, 951, 488, GOLD, 2)
    draw_diamond(cv, 120, 458, 7, GOLD)
    draw_diamond(cv, 904, 458, 7, GOLD)
    draw_text(cv, "DETAIL PASSPORT", 512, 470, 36, GOLD_BRIGHT, align='center',
              tracking=3.0)

    # ---- NAME row (P2: name 72, handle 31)
    draw_text(cv, "NAME", 72, 518, 26, GOLD_MED, tracking=2.5)
    draw_text(cv, "Haidil Dariell", 72, 596, 72, CREAM)
    draw_text(cv, "(@haidildariell)", 72, 640, 31, GOLD)
    # decorative beamed notes filling the right side of the name row
    draw_beamed_note(cv, 838, 560, 520, GOLD_DIM, head_w=30.0)
    draw_beamed_note(cv, 892, 548, 520, GOLD_DIM, head_w=30.0)
    cv.polygon_fill([(838 + 12, 520), (892 + 12, 520), (892 + 12, 532),
                     (838 + 12, 532)], GOLD_DIM)
    draw_eighth_note(cv, 922, 592, 34, GOLD_DIM)

    # divider
    cv.hline(72, 951, 668, GOLD_DIM, thick=1)

    # ---- PRELUDE PASS row (P2: number 76, chip thickened)
    draw_text(cv, "PRELUDE PASS", 72, 700, 26, GOLD_MED, tracking=2.5)
    draw_text(cv, "№ 047", 72, 784, 76, GOLD_BRIGHT)
    # chip on the right of the pass number
    cv.rect_outline(700, 720, 951, 776, GOLD, 3)
    draw_text(cv, "DAY 1", 825, 758, 30, GOLD, align='center', tracking=2.0)

    # divider
    cv.hline(72, 951, 806, GOLD_DIM, thick=1)

    # ---- MELODY row (P2: note names 30, re-spaced for footer breathing room)
    draw_text(cv, "MELODY", 72, 844, 26, GOLD_MED, tracking=2.5)
    staff_top = 874
    spacing = 12
    x0, x1 = 92, 932
    for i in range(5):
        y = staff_top + i * spacing
        cv.hline(x0, x1, y, GOLD_MED, thick=2)
    # melody C E G A G E D C; pitch heights (px above bottom line)
    # bottom line y = staff_top + 4*spacing = 918
    bottom = staff_top + 4 * spacing
    pitch_y = {
        'C': bottom + 12,   # ledger line below
        'D': bottom + 6,
        'E': bottom,
        'G': bottom - 12,
        'A': bottom - 18,
    }
    notes = ['C', 'E', 'G', 'A', 'G', 'E', 'D', 'C']
    xs = [140 + i * 112 for i in range(8)]
    beam_y = 854
    for nx, n in zip(xs, notes):
        ny = pitch_y[n]
        if n == 'C':
            cv.hline(nx - 20, nx + 20, ny, CREAM, thick=3)
        draw_beamed_note(cv, nx, ny, beam_y, CREAM, head_w=26.0)
    # shared beam across the stems
    cv.polygon_fill([(xs[0] + 11, beam_y), (xs[-1] + 11, beam_y),
                     (xs[-1] + 11, beam_y + 11), (xs[0] + 11, beam_y + 11)],
                    CREAM)
    # note names under each note
    for nx, n in zip(xs, notes):
        draw_text(cv, n, nx, 958, 30, GOLD_BRIGHT, align='center')

    # ---- footer (re-aligned, P4)
    cv.hline(300, 723, 984, GOLD_DIM, thick=1)
    draw_text(cv, "SYMPHONY • Rhapsody No. 1 • BNB Chain", 512, 1000,
              22, MUTED, align='center', tracking=1.0)
    return cv


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else '/output/entry.png'
    cv = build()
    n = write_png(cv, out)
    print(f"wrote {out} ({n} bytes)")


if __name__ == '__main__':
    main()
