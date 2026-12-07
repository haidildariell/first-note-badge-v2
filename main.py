#!/usr/bin/env python3
"""Render the First Note badge as a 1024x1024 passport-style PNG.

Self-contained: Python 3.13 standard library only, no PIL, no network,
no files read at runtime. Writes a single PNG to /output/entry.png
(or the path given as argv[1]). The output is deterministic — the same
bytes on every run.

v2 keeps v1's layout and identity (Haidil Dariell, @haidildariell,
Prelude Pass No 047, melody C E G A G E D C drawn by the program)
and strengthens it:
  - the seal dominates more: radius 170 -> 185, main ring 5 -> 7 thick,
    a second outer stamp ring at r=197 plus speckle texture, arc text
    28 -> 32 set on a tighter 162 radius so glyphs clear the ring,
    centre note 56 -> 66;
  - legibility up: name 70 -> 72, pass number 72 -> 76, melody note
    names 32 -> 30 with extra footer breathing room, labels enlarged;
  - the seal sits at the optical centre of the top half, bigger, so
    it owns the canvas; side decorations slimmed;
  - framing tightened to a 4px vertical grid, diamond ornaments flank
    the DETAIL PASSPORT title, the DAY 1 chip is thicker, footer
    re-aligned.
No on-chain registration is performed or implied.
"""

import math, struct, sys, zlib
from binascii import crc32 as _crc32

W, H = 1024, 1024

# palette ---------------------------------------------------------------
# Colours live in one table; the module-level names below are unpacked
# from it so the drawing code below can keep using short names.
_PALETTE = {
    "navy_top": (14, 21, 46),
    "navy_bot": (8, 13, 30),
    "navy_panel": (24, 30, 58),
    "gold": (232, 194, 104),
    "gold_bright": (247, 222, 144),
    "gold_med": (201, 164, 82),
    "gold_dim": (150, 118, 58),
    "gold_deep": (96, 72, 28),
    "cream": (246, 242, 230),
    "muted": (172, 182, 208),
    "faint_line": (88, 96, 130),
}
(NAVY_TOP, NAVY_BOT, NAVY_PANEL, GOLD, GOLD_BRIGHT, GOLD_MED, GOLD_DIM,
 GOLD_DEEP, CREAM, MUTED, FAINT_LINE) = (
    _PALETTE["navy_top"], _PALETTE["navy_bot"], _PALETTE["navy_panel"],
    _PALETTE["gold"], _PALETTE["gold_bright"], _PALETTE["gold_med"],
    _PALETTE["gold_dim"], _PALETTE["gold_deep"], _PALETTE["cream"],
    _PALETTE["muted"], _PALETTE["faint_line"],
)

# canvas ---------------------------------------------------------------
_DISK_MEMO = {}


def disk_offsets(radius):
    """Integer (dx, dy) offsets inside a disc of the given radius."""
    hit = _DISK_MEMO.get(radius)
    if hit is not None:
        return hit
    edge = int(math.ceil(radius))
    limit = radius * radius + 0.01
    found = [(a, b) for b in range(-edge, edge + 1)
             for a in range(-edge, edge + 1)
             if a * a + b * b <= limit]
    _DISK_MEMO[radius] = found
    return found


class Canvas:
    def __init__(self, width, height):
        self.w, self.h = width, height
        self.px = bytearray(3 * width * height)

    def fill_vertical_gradient(self, top, bot):
        denom = max(1, self.h - 1)
        for y in range(self.h):
            f = y / denom
            line_bytes = bytes(int(top[c] + (bot[c] - top[c]) * f)
                             for c in range(3)) * self.w
            start = y * self.w * 3
            self.px[start:start + self.w * 3] = line_bytes

    def set(self, px, py, color, opacity=1.0):
        ix, iy = int(px), int(py)
        if 0 <= ix < self.w and 0 <= iy < self.h:
            off = (iy * self.w + ix) * 3
            if opacity >= 1.0:
                for ch in range(3):
                    self.px[off + ch] = color[ch]
            else:
                for ch in range(3):
                    cur = self.px[off + ch]
                    self.px[off + ch] = int(cur + (color[ch] - cur) * opacity)

    def disc(self, cx, cy, radius, color, alpha=1.0):
        for ox, oy in disk_offsets(radius):
            self.set(cx + ox, cy + oy, color, alpha)

    def hline(self, x0, x1, row, color, thick=1, alpha=1.0):
        top = max(0, int(row - thick / 2))
        bot = min(self.h, int(row + thick / 2) + 1)
        left = max(0, int(x0))
        right = min(self.w, int(x1) + 1)
        for j in range(top, bot):
            for i in range(left, right):
                self.set(i, j, color, alpha)

    def vline(self, col, y0, y1, color, thick=1, alpha=1.0):
        left = max(0, int(col - thick / 2))
        right = min(self.w, int(col + thick / 2) + 1)
        top = max(0, int(y0))
        bot = min(self.h, int(y1) + 1)
        for i in range(left, right):
            for j in range(top, bot):
                self.set(i, j, color, alpha)

    def rect(self, xa, ya, xb, yb, color, opacity=1.0):
        left = max(0, int(xa))
        right = min(self.w, int(xb) + 1)
        top = max(0, int(ya))
        bot = min(self.h, int(yb) + 1)
        width = max(0, right - left)
        if width <= 0:
            return None
        row_bytes = bytes(color) * width
        for yy in range(top, bot):
            off = (yy * self.w + left) * 3
            if opacity >= 1.0:
                self.px[off:off + width * 3] = row_bytes
            else:
                for xx in range(left, right):
                    self.set(xx, yy, color, opacity)

    def rect_outline(self, xa, ya, xb, yb, color, thick=1):
        sides = [
            (xa, ya, xb, ya + thick - 1),
            (xa, yb - thick + 1, xb, yb),
            (xa, ya, xa + thick - 1, yb),
            (xb - thick + 1, ya, xb, yb),
        ]
        for a, b, c, d in sides:
            self.rect(a, b, c, d, color)

    def line(self, ax, ay, bx, by, color, thick=1.0, alpha=1.0):
        """Thick line via disc sampling along the segment."""
        half = thick / 2.0
        length = math.hypot(bx - ax, by - ay)
        if length < 0.5:
            self.disc(ax, ay, half, color, alpha)
            return None
        step = max(0.6, half * 0.75)
        steps = int(length / step) + 1
        for k in range(steps + 1):
            t = k / steps
            self.disc(ax + (bx - ax) * t, ay + (by - ay) * t, half, color, alpha)

    def polyline(self, points, color, thick=1.0, alpha=1.0):
        for u, v in zip(points, points[1:]):
            self.line(u[0], u[1], v[0], v[1], color, thick, alpha)

    def circle_outline(self, cx, cy, radius, color, width=1.0, alpha=1.0):
        half = width / 2.0
        step = max(0.5, half * 0.7)
        steps = max(24, int(2 * math.pi * radius / step))
        for k in range(steps + 1):
            ang = 2 * math.pi * k / steps
            self.disc(cx + radius * math.cos(ang), cy + radius * math.sin(ang),
                      half, color, alpha)

    def ellipse_fill(self, cx, cy, rx, ry, color, tilt_deg=0.0, alpha=1.0):
        tilt = math.radians(tilt_deg)
        c, s = math.cos(tilt), math.sin(tilt)
        left = int(cx - rx - 2)
        right = int(cx + rx + 2)
        top = int(cy - ry - 2)
        bot = int(cy + ry + 2)
        for yy in range(max(0, top), min(self.h, bot + 1)):
            for xx in range(max(0, left), min(self.w, right + 1)):
                ox, oy = xx - cx, yy - cy
                u = ox * c + oy * s
                v = -ox * s + oy * c
                if (u / rx) ** 2 + (v / ry) ** 2 <= 1.0:
                    self.set(xx, yy, color, alpha)

    def polygon_fill(self, verts, color, alpha=1.0):
        """Scanline fill for a simple polygon (list of (x, y))."""
        if len(verts) < 3:
            return None
        ylo = max(0, int(math.floor(min(p[1] for p in verts))))
        yhi = min(self.h - 1, int(math.ceil(max(p[1] for p in verts))))
        sides = []
        for i, (ax, ay) in enumerate(verts):
            bx, by = verts[(i + 1) % len(verts)]
            if ay != by:
                sides.append((ax, ay, bx, by))
        for yy in range(ylo, yhi + 1):
            scan = yy + 0.5
            cuts = []
            for ax, ay, bx, by in sides:
                if (ay <= scan < by) or (by <= scan < ay):
                    t = (scan - ay) / (by - ay)
                    cuts.append(ax + (bx - ax) * t)
            cuts.sort()
            for k in range(0, len(cuts) - 1, 2):
                a = max(0, int(math.ceil(cuts[k])))
                b = min(self.w, int(math.floor(cuts[k + 1])) + 1)
                for xx in range(a, b):
                    self.set(xx, yy, color, alpha)

    def radial_glow(self, cx, cy, reach, color, peak_alpha):
        """Soft radial glow, alpha fading linearly to 0 at radius."""
        xlo = max(0, int(cx - reach))
        xhi = min(self.w - 1, int(cx + reach))
        ylo = max(0, int(cy - reach))
        yhi = min(self.h - 1, int(cy + reach))
        for yy in range(ylo, yhi + 1):
            for xx in range(xlo, xhi + 1):
                dist = math.hypot(xx - cx, yy - cy)
                if dist < reach:
                    self.set(xx, yy, color, peak_alpha * (1.0 - dist / reach))


# ------------------------------------------------------- stroke font
# Glyphs as polylines in a 6-wide x 13-tall grid. Baseline y=10,
# cap top y=0, x-height 3..10, descenders down to y=13.
# Each glyph is one compact string: strokes separated by "|", points
# inside a stroke separated by spaces, coordinates by commas.
_GLYPH_SPECS = {
    'A': "0,10 3,0 6,10|1.6,6.5 4.4,6.5",
    'B': "0,0 0,10|0,0 3.8,0 5.2,1.5 5.2,3.2 3.8,4.6 0,4.6|0,4.6 4.2,4.6 5.6,6 5.6,8 4.2,10 0,10",
    'C': "5.6,2 4,0 2,0 0,2 0,8 2,10 4,10 5.6,8",
    'D': "0,0 0,10|0,0 3.8,0 6,2.2 6,7.8 3.8,10 0,10",
    'E': "0,0 0,10|0,0 5.2,0|0,5 4.2,5|0,10 5.2,10",
    'F': "0,0 0,10|0,0 5.2,0|0,5 4.2,5",
    'G': "5.6,2 4,0 2,0 0,2 0,8 2,10 4,10 6,8 6,5 3.4,5",
    'H': "0,0 0,10|6,0 6,10|0,5 6,5",
    'I': "3,0 3,10|1,0 5,0|1,10 5,10",
    'J': "5.4,0 5.4,7.5 4.4,10 2,10 1,8.5",
    'K': "0,0 0,10|5.4,0 0.8,5.4|5.4,10 1.8,5.4",
    'L': "0,0 0,10|0,10 5.6,10",
    'M': "0,10 0,0 3,6.5 6,0 6,10",
    'N': "0,10 0,0 6,10 6,0",
    'O': "2,0 4,0 6,2 6,8 4,10 2,10 0,8 0,2 2,0",
    'P': "0,0 0,10|0,0 4,0 6,1.8 6,3.6 4,5.2 0,5.2",
    'Q': "2,0 4,0 6,2 6,8 4,10 2,10 0,8 0,2 2,0|3.4,7 6,10",
    'R': "0,0 0,10|0,0 4,0 6,1.8 6,3.6 4,5.2 0,5.2|3.2,5.2 6,10",
    'S': "5.6,2 4.2,0 2,0 0.8,1.2 0.8,3.2 2,4.6 4,5.4 5.2,6.8 5.2,8.8 4,10 2,10 0.4,8.6",
    'T': "0,0 6,0|3,0 3,10",
    'U': "0,0 0,8 1.2,10 4.8,10 6,8 6,0",
    'V': "0,0 3,10 6,0",
    'W': "0,0 1.5,10 3,5 4.5,10 6,0",
    'X': "0,0 6,10|6,0 0,10",
    'Y': "0,0 3,5 6,0|3,5 3,10",
    'Z': "0,0 6,0 0,10 6,10",
    'a': "2,3 4,3 5.2,4.4 5.2,8.4 4,10 2,10 0.8,8.6 0.8,4.6 2,3|5.2,3 5.2,10",
    'b': "1,0 1,10|1,6.8 2,3 4,3 5.4,4.6 5.4,7.6 4,10 2,10 1,8",
    'c': "5.2,4.6 4,3 2,3 0.8,4.6 0.8,8 2,10 4,10 5.2,8.4",
    'd': "5,0 5,10|5,6.8 4,3 2,3 0.6,4.6 0.6,7.6 2,10 4,10 5,8",
    'e': "5.2,8.4 4,10 2,10 0.8,8 0.8,5 2,3 4,3 5.2,4.6 5.2,6 0.8,6",
    'f': "3.6,0 2,0.6 1.2,2.2 1.2,10|0.4,4 3.8,4",
    'g': "2,3 4,3 5.2,4.4 5.2,8.4 4,10 2,10 0.8,8.6 0.8,4.6 2,3|5.2,8 5.2,11.8 4,13 2,13 0.8,11.8",
    'h': "1,0 1,10|1,5.2 2.2,3 4,3 5.4,4.6 5.4,10",
    'i': "3,3 3,10|2.6,0.6 3.4,0.6 3.4,1.4 2.6,1.4 2.6,0.6",
    'j': "4,3 4,11 3,13 1.6,13 0.8,11.8|3.6,0.6 4.4,0.6 4.4,1.4 3.6,1.4 3.6,0.6",
    'k': "1,0 1,10|4.8,3 1.4,6.6|5.2,10 2,6.6",
    'l': "2.6,0 2.6,9 3.6,10",
    'm': "1,10 1,4.2 2,3 3,4.6|3,4.6 3,10|3,4.6 4,3 5,3 5.4,4.2 5.4,10",
    'n': "1,10 1,3.4 2,3 4,3 5.2,4.4 5.2,10",
    'o': "2,3 4,3 5.2,4.4 5.2,8 4,10 2,10 0.8,8 0.8,4.6 2,3",
    'p': "1,3 1,13|1,6.8 2,3 4,3 5.4,4.6 5.4,7.6 4,10 2,10 1,8",
    'q': "5,3 5,13|5,6.8 4,3 2,3 0.6,4.6 0.6,7.6 2,10 4,10 5,8",
    'r': "1,10 1,3|1,5.4 2.2,3 4,3 5,4",
    's': "5.2,4.6 4,3 2,3 0.8,4 0.8,5.8 2,7 4,7 5.2,8 5.2,9.4 4,10 2,10 0.8,8.6",
    't': "3,0 3,9 4,10|1,3.6 5,3.6",
    'u': "1,3 1,8 2,10 4,10 5,10 5,3",
    'v': "1,3 3,10 5,3",
    'w': "1,3 2,10 3,6 4,10 5,3",
    'x': "1,3 5,10|5,3 1,10",
    'y': "1,3 3,8 5,3|3,8 3,12 2,13 0.8,12.4",
    'z': "1,3 5,3 1,10 5,10",
    '0': "2,0 4,0 6,2 6,8 4,10 2,10 0,8 0,2 2,0",
    '1': "2.2,1.4 3.6,0 3.6,10|1.2,10 5.4,10",
    '2': "1,2.2 2,0 4.2,0 5.4,1.8 5.4,4 1,10 5.6,10",
    '3': "1,1.2 2.6,0 4.4,0 5.6,1.6 4.6,4.2 5.6,5.8 5.6,8.2 4.2,10 2.4,10 1,8.6",
    '4': "5,0 5,10|0.4,7 5.6,7|4.4,0 0.4,7",
    '5': "5.6,0 1,0 1,4.4 3,4.4 5,5.6 5.6,8 4.4,10 2,10 0.8,8.4",
    '6': "5,2 4,0.4 2,0 0.8,2 0.4,6 1,9 3,10 5,9 5.6,7 5,5 3.4,4 1.4,5",
    '7': "0.6,0 5.6,0 2.8,10",
    '8': "2,0 4,0 5.4,1.6 5.4,3.6 4,5.4 2,5.4 0.6,3.6 0.6,1.6 2,0|2,5.4 4,5.4 5.6,7 5.6,8.6 4.2,10 1.8,10 0.4,8.6 0.4,7 2,5.4",
    '9': "1,8 2,10 4,10 5.2,8 5.6,4 5,1 3,0 1,1 0.4,3 1,5.2 2.6,6 4.6,5",
    '.': "2.2,9 3.8,9 3.8,10.4 2.2,10.4 2.2,9",
    ':': "2.2,2.8 3.8,2.8 3.8,4.4 2.2,4.4 2.2,2.8|2.2,7.6 3.8,7.6 3.8,9.2 2.2,9.2 2.2,7.6",
    '(': "4.4,0 2.6,1.2 1.8,5 2.6,8.8 4.4,10",
    ')': "1.6,0 3.4,1.2 4.2,5 3.4,8.8 1.6,10",
    '-': "1,5 5,5",
    '/': "5,10 1,0",
    '№': "0,10 0,0 3.6,10 3.6,0|4.4,0.4 5.4,0.4 6,1.4 6,2.6 5.4,3.4 4.4,3.4 4,2.4 4,1.4 4.4,0.4|0,12.4 6,12.4",
}


def _num(tok):
    return float(tok) if "." in tok else int(tok)


def _decode_glyphs(specs):
    out = {}
    for ch, spec in specs.items():
        out[ch] = [[tuple(_num(c) for c in pt.split(","))
                    for pt in stroke.split()]
                   for stroke in spec.split("|")]
    return out


GLYPHS = _decode_glyphs(_GLYPH_SPECS)

def _decode_adv(spec):
    out = {}
    for item in spec.split(";"):
        out[item[0]] = float(item[2:])
    return out


ADV = _decode_adv(
    "I:4.6;i:3.4;j:3.6;l:3.4;.:3.4;::3.6;(:3.8;):3.8; :3.6;-:4.6;"
    "/:4.6;1:4.6;f:3.8;r:4.4;t:4.2;№:7.2")
DEFAULT_ADV = 7.0


def text_width(txt, size):
    unit = size / 10.0
    total = 0.0
    for ch in txt:
        total += ADV.get(ch, DEFAULT_ADV) * unit
    return total


def _spin(lx, ly, co, si):
    return (lx * co - ly * si, lx * si + ly * co)


def draw_glyph(cv, ch, cx, cy, size, color, rot=0.0):
    """Draw glyph centred at (cx, cy); glyph box centre is (3, 5) in grid."""
    if ch == ' ':
        return None
    strokes = GLYPHS.get(ch)
    if strokes is None:
        return None
    unit = size / 10.0
    thick = max(1.6, size * 0.115)
    ang = math.radians(rot)
    co, si = math.cos(ang), math.sin(ang)
    for stroke in strokes:
        path = []
        for gx, gy in stroke:
            lx = (gx - 3.0) * unit
            ly = (gy - 5.0) * unit
            rx, ry = _spin(lx, ly, co, si)
            path.append((cx + rx, cy + ry))
        cv.polyline(path, color, thick)


def draw_dot(cv, cx, cy, size, color):
    radius = max(1.5, size * 0.16)
    cv.disc(cx, cy, radius, color)


def draw_text(cv, txt, x, base_y, size, color, align='left', tracking=0.0):
    """Draw text; x is left (align left) or centre (align center)."""
    unit = size / 10.0
    gaps = max(0, len(txt) - 1)
    total = text_width(txt, size) + tracking * gaps
    starts = {'center': x - total / 2.0, 'right': x - total, 'left': x}
    cursor = starts.get(align, x)
    cy = base_y - 5.0 * unit  # glyph centre y from baseline
    for ch in txt:
        adv = ADV.get(ch, DEFAULT_ADV)
        if ch == '•':
            draw_dot(cv, cursor + 3.6 * unit / 2, cy, size, color)
        else:
            draw_glyph(cv, ch, cursor + adv * unit / 2, cy, size, color)
        cursor += adv * unit + tracking


def _arc_slot(a, direction, wpx, radius):
    return a + direction * (wpx / 2.0) / radius


def draw_arc_text(cv, txt, cx, cy, radius, size, color, mid_deg,
                  flip=False, tracking=0.0):
    """Text along a circle. mid_deg: 0 = top, clockwise positive.
    flip=True for the bottom arc so letters read upright from outside."""
    unit = size / 10.0
    widths = [ADV.get(ch, DEFAULT_ADV) * unit for ch in txt]
    gaps = max(0, len(txt) - 1)
    span_px = sum(widths) + tracking * gaps
    span_rad = span_px / radius
    middle = math.radians(mid_deg)
    direction = -1.0 if flip else 1.0
    a = middle - direction * span_rad / 2.0
    for ch, wpx in zip(txt, widths):
        ang = _arc_slot(a, direction, wpx, radius)
        gx = cx + radius * math.sin(ang)
        gy = cy - radius * math.cos(ang)
        rot = math.degrees(ang) + (180.0 if flip else 0.0)
        if ch == '•':
            draw_dot(cv, gx, gy, size, color)
        else:
            draw_glyph(cv, ch, gx, gy, size, color, rot=rot)
        a += direction * (wpx / radius + tracking / radius)


# ------------------------------------------------------- music drawing
def _note_head(cv, cx, cy, head_w, color):
    rx = head_w / 2.0
    ry = head_w * 0.36
    cv.ellipse_fill(cx, cy, rx, ry, color, tilt_deg=-18)
    return rx, ry


def _bez_point(p0, p1, p2, t):
    u = 1.0 - t
    return (u ** 2 * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
            u ** 2 * p0[1] + 2 * u * t * p1[1] + t * t * p2[1])


def draw_eighth_note(cv, cx, cy, size, color, with_flag=True):
    """Eighth note: tilted ellipse head, stem up, curved flag.
    (cx, cy) = centre of the note head. size = head width."""
    rx, ry = _note_head(cv, cx, cy, size, color)
    sx, stop = cx + rx * 0.82, cy - size * 2.1
    cv.line(sx, cy - ry * 0.4, sx, stop, color,
            thick=max(2.0, size * 0.09))
    if not with_flag:
        return None
    p0 = (sx, stop)
    p1 = (sx + size * 0.85, stop + size * 0.35)
    p2 = (sx + size * 0.55, stop + size * 1.05)
    pts = [_bez_point(p0, p1, p2, i / 16.0) for i in range(17)]
    cv.polyline(pts, color, thick=max(2.0, size * 0.10))


def draw_beamed_note(cv, cx, cy, beam_y, color, hw=26.0):
    """Note head + stem up to a shared horizontal beam."""
    rx, ry = _note_head(cv, cx, cy, hw, color)
    sx = cx + rx * 0.82
    cv.line(sx, cy - ry * 0.4, sx, beam_y, color,
            thick=max(2.5, hw * 0.11))


def draw_diamond(cv, cx, cy, half, color):
    """Small filled diamond ornament (care detail, P4)."""
    corners = [(cx, cy - half), (cx + half, cy),
               (cx, cy + half), (cx - half, cy)]
    cv.polygon_fill(corners, color)


# ------------------------------------------------------- png writer
def _png_chunk(kind, data):
    head = struct.pack('>I', len(data)) + kind + data
    return head + struct.pack('>I', _crc32(kind + data) & 0xFFFFFFFF)


def write_png(cv, dest):
    stride = 3 * cv.w
    rows = []
    for row in range(cv.h):
        rows.append(b'\x00')  # filter: none
        off = row * stride
        rows.append(bytes(cv.px[off:off + stride]))
    comp = zlib.compress(b''.join(rows), 9)
    fmt = '>IIBBBBB'
    ihdr = struct.pack(fmt, cv.w, cv.h, 8, 2, 0, 0, 0)
    png = bytes((0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A))
    png += _png_chunk(b'IHDR', ihdr)
    png += _png_chunk(b'IDAT', comp)
    png += _png_chunk(b'IEND', b'')
    with open(dest, 'wb') as f:
        f.write(png)
    total = len(png)
    return total


def _draw_frame(cv):
    """Gold frame: outer + inner outlines, corner ornaments."""
    frames = [(18, 18, 1005, 1005, GOLD, 3), (32, 32, 991, 991, GOLD_DIM, 1)]
    for xa, ya, xb, yb, shade, thick in frames:
        cv.rect_outline(xa, ya, xb, yb, shade, thick)
    corners = [(44, 44, 1, 1), (979, 44, -1, 1),
               (44, 979, 1, -1), (979, 979, -1, -1)]
    for px, py, dx, dy in corners:
        cv.line(px, py, px + 26 * dx, py, GOLD, 2)
        cv.line(px, py, px, py + 26 * dy, GOLD, 2)


def _draw_seal(cv):
    """FIRST NOTE seal, enlarged and stamp-like (P1 + P3).
    Double stamp border: outer ring r=197 + main ring r=185 (thick 7),
    inner ring r=162, ink-speckle dots between the two outer rings."""
    cx, cy = 512, 228
    cv.circle_outline(cx, cy, 197, GOLD_DIM, 3)
    cv.circle_outline(cx, cy, 185, GOLD, 7)
    cv.circle_outline(cx, cy, 162, GOLD_MED, 2)
    # faint inner disc to lift the seal off the background
    cv.ellipse_fill(cx, cy, 160, 160, NAVY_PANEL, alpha=0.55)
    cv.circle_outline(cx, cy, 160, GOLD_DIM, 1)
    # speckles: deterministic ink dots on the stamp border
    for k in range(28):
        ang = 2 * math.pi * k / 28.0
        rr = 191 + 3.0 * math.sin(k * 12.9898) * math.cos(k * 4.1414)
        dx = cx + rr * math.cos(ang)
        dy = cy + rr * math.sin(ang)
        cv.disc(dx, dy, 2.2, GOLD, alpha=0.5)
    # dots separating the top and bottom arc texts
    draw_dot(cv, cx - 174, cy, 22, GOLD)
    draw_dot(cv, cx + 174, cy, 22, GOLD)
    # arc text: bigger top arc (32) + bottom arc (19), wider tracking.
    # Radius 162 keeps every glyph clear of the thick main ring
    # (ring inner edge 181.5; glyph outer edge 162 + 16 = 178).
    draw_arc_text(cv, "FIRST NOTE", cx, cy, 162, 32, GOLD_BRIGHT, 0, tracking=1.5)
    draw_arc_text(cv, "SOUNDCHECK • DAY 1", cx, cy, 162, 19, GOLD, 180, flip=True, tracking=1.0)
    # bigger eighth note in the middle of the seal
    draw_eighth_note(cv, cx - 6, 244, 66, GOLD_BRIGHT)
    # small straight line under the note, inside the seal
    draw_text(cv, "SYMPHONY PRELUDE", cx, 324, 19, GOLD_MED, align='center', tracking=1.5)


def _draw_bar(cv):
    """DETAIL PASSPORT bar (re-spaced down to fit the bigger seal)."""
    bx0, by0, bx1, by1 = 72, 428, 951, 488
    panel = (30, 24, 8)
    cv.rect(bx0, by0, bx1, by1, panel)
    cv.rect_outline(bx0, by0, bx1, by1, GOLD, 2)
    for dx in (120, 904):
        draw_diamond(cv, dx, 458, 7, GOLD)
    title = "DETAIL PASSPORT"
    draw_text(cv, title, 512, 470, 36, GOLD_BRIGHT, align='center', tracking=3.0)


def _draw_name_row(cv):
    """NAME row (P2: name 72, handle 31)."""
    rows = [("NAME", 518, 26, GOLD_MED, 2.5),
            ("Haidil Dariell", 596, 72, CREAM, 0.0),
            ("(@haidildariell)", 640, 31, GOLD, 0.0)]
    for text, y, size, shade, track in rows:
        draw_text(cv, text, 72, y, size, shade, tracking=track)
    # decorative beamed notes filling the right side of the name row
    for bx, by in ((838, 560), (892, 548)):
        draw_beamed_note(cv, bx, by, 520, GOLD_DIM, hw=30.0)
    beam = [(838 + 12, 520), (892 + 12, 520), (892 + 12, 532),
            (838 + 12, 532)]
    cv.polygon_fill(beam, GOLD_DIM)
    draw_eighth_note(cv, 922, 592, 34, GOLD_DIM)


def _draw_pass_row(cv):
    """PRELUDE PASS row (P2: number 76, chip thickened)."""
    rows = [("PRELUDE PASS", 700, 26, GOLD_MED, 2.5),
            ("№ 047", 784, 76, GOLD_BRIGHT, 0.0)]
    for text, y, size, shade, track in rows:
        draw_text(cv, text, 72, y, size, shade, tracking=track)
    # chip on the right of the pass number
    cx0, cy0, cx1, cy1 = 700, 720, 951, 776
    cv.rect_outline(cx0, cy0, cx1, cy1, GOLD, 3)
    label = "DAY 1"
    draw_text(cv, label, 825, 758, 30, GOLD, align='center', tracking=2.0)


def _draw_melody(cv):
    """MELODY row (P2: note names 30, re-spaced for footer breathing room)."""
    draw_text(cv, "MELODY", 72, 844, 26, GOLD_MED, tracking=2.5)
    top_y, step = 874, 12
    lx, rx = 92, 932
    for i in range(5):
        yy = top_y + i * step
        cv.hline(lx, rx, yy, GOLD_MED, thick=2)
    # melody C E G A G E D C; pitch heights (px above bottom line)
    # bottom line y = top_y + 4*step = 918
    bottom = top_y + 4 * step
    offsets = [('C', 12), ('D', 6), ('E', 0), ('G', -12), ('A', -18)]
    pitch_y = {n: bottom + off for n, off in offsets}
    notes = "C E G A G E D C".split()
    xs = [140 + 112 * i for i in range(len(notes))]
    beam_y = top_y - 20
    for px, note in zip(xs, notes):
        py = pitch_y[note]
        if note == 'C':
            cv.hline(px - 20, px + 20, py, CREAM, thick=3)
        draw_beamed_note(cv, px, py, beam_y, CREAM, hw=26.0)
    # shared beam across the stems
    beam = [(xs[0] + 11, beam_y), (xs[-1] + 11, beam_y),
            (xs[-1] + 11, beam_y + 11), (xs[0] + 11, beam_y + 11)]
    cv.polygon_fill(beam, CREAM)
    # note names under each note
    for px, note in zip(xs, notes):
        draw_text(cv, note, px, 958, 30, GOLD_BRIGHT, align='center')


def _draw_footer(cv):
    """Footer (re-aligned, P4)."""
    fx0, fx1, fy = 300, 723, 984
    cv.hline(fx0, fx1, fy, GOLD_DIM, thick=1)
    foot = "SYMPHONY • Rhapsody No. 1 • BNB Chain"
    draw_text(cv, foot, 512, 1000, 22, MUTED, align='center', tracking=1.0)


# ------------------------------------------------------- composition
def build():
    cv = Canvas(W, H)
    cv.fill_vertical_gradient(NAVY_TOP, NAVY_BOT)
    # soft gold glow behind the seal (wider, matches the bigger seal)
    cv.radial_glow(512, 228, 330, GOLD, 0.11)
    _draw_frame(cv)
    _draw_seal(cv)
    _draw_bar(cv)
    _draw_name_row(cv)
    # divider
    cv.hline(x0=72, x1=951, row=668, color=GOLD_DIM, thick=1)
    _draw_pass_row(cv)
    # divider
    cv.hline(x0=72, x1=951, row=806, color=GOLD_DIM, thick=1)
    _draw_melody(cv)
    _draw_footer(cv)
    return cv


def _out_path():
    if len(sys.argv) > 1:
        return sys.argv[1]
    return '/output/entry.png'


def main():
    out = _out_path()
    canvas = build()
    n = write_png(canvas, out)
    print("wrote %s (%d bytes)" % (out, n))


if __name__ == '__main__':
    main()
