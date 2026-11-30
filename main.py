#!/usr/bin/env python3
"""Cutest Cat Picture Showdown -- one original cute cat picture.

Draws a ginger kitten peeking out of a soft blanket, playing with a
ball of yarn, using only the Python standard library. The picture is
rendered into an in-memory RGB buffer with simple raster shapes
(circles, ellipses, triangles, gradients) and written out as a PNG
with a small zlib+struct encoder.
"""

import math
import os
import struct
import sys
import zlib

W = 900
H = 900


def clamp(v, lo=0, hi=255):
    return lo if v < lo else hi if v > hi else int(v)


def lerp(a, b, t):
    return a + (b - a) * t


class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)

    def set(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i] = color[0]
            self.px[i + 1] = color[1]
            self.px[i + 2] = color[2]

    def get(self, x, y):
        i = (y * self.w + x) * 3
        return self.px[i], self.px[i + 1], self.px[i + 2]

    def blend(self, x, y, color, alpha):
        if 0 <= x < self.w and 0 <= y < self.h and alpha > 0:
            i = (y * self.w + x) * 3
            for c in range(3):
                self.px[i + c] = clamp(
                    self.px[i + c] * (1 - alpha) + color[c] * alpha)

    def vgrad(self, top, bottom):
        for y in range(self.h):
            t = y / max(1, self.h - 1)
            col = tuple(clamp(lerp(top[c], bottom[c], t)) for c in range(3))
            for x in range(self.w):
                self.set(x, y, col)

    def disc(self, cx, cy, r, color, alpha=1.0):
        r2 = r * r
        x0 = max(0, int(cx - r) - 1)
        x1 = min(self.w - 1, int(cx + r) + 1)
        y0 = max(0, int(cy - r) - 1)
        y1 = min(self.h - 1, int(cy + r) + 1)
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                dx = x - cx
                dy = y - cy
                d2 = dx * dx + dy * dy
                if d2 <= r2:
                    edge = 1.0
                    d = math.sqrt(d2)
                    if d > r - 1.5:
                        edge = max(0.0, (r - d) / 1.5)
                    self.blend(x, y, color, alpha * edge)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        x0 = max(0, int(cx - rx) - 1)
        x1 = min(self.w - 1, int(cx + rx) + 1)
        y0 = max(0, int(cy - ry) - 1)
        y1 = min(self.h - 1, int(cy + ry) + 1)
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                v = ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2
                if v <= 1.0:
                    edge = 1.0
                    if v > 0.97:
                        edge = max(0.0, (1.0 - v) / 0.03)
                    self.blend(x, y, color, alpha * edge)

    def triangle(self, p1, p2, p3, color, alpha=1.0):
        x0 = max(0, int(min(p1[0], p2[0], p3[0])) - 1)
        x1 = min(self.w - 1, int(max(p1[0], p2[0], p3[0])) + 1)
        y0 = max(0, int(min(p1[1], p2[1], p3[1])) - 1)
        y1 = min(self.h - 1, int(max(p1[1], p2[1], p3[1])) + 1)

        def sign(a, b, c):
            return (a[0] - c[0]) * (b[1] - c[1]) - (b[0] - c[0]) * (a[1] - c[1])

        d = sign(p1, p2, p3)
        if d == 0:
            return
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                p = (x + 0.5, y + 0.5)
                s1 = sign(p, p1, p2)
                s2 = sign(p, p2, p3)
                s3 = sign(p, p3, p1)
                neg = (s1 < 0) or (s2 < 0) or (s3 < 0)
                pos = (s1 > 0) or (s2 > 0) or (s3 > 0)
                if not (neg and pos):
                    self.blend(x, y, color, alpha)

    def thick_line(self, x1, y1, x2, y2, width, color, alpha=1.0):
        steps = int(max(abs(x2 - x1), abs(y2 - y1))) + 1
        r = width / 2.0
        for i in range(steps + 1):
            t = i / max(1, steps)
            self.disc(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color, alpha)

    def arc(self, cx, cy, r, a0, a1, width, color, alpha=1.0):
        steps = max(8, int(abs(a1 - a0) * r / 4))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pt = (cx + r * math.cos(a), cy + r * math.sin(a))
            if prev is not None:
                self.thick_line(prev[0], prev[1], pt[0], pt[1], width, color, alpha)
            prev = pt

    def rounded_rect(self, x0, y0, x1, y1, rad, color, alpha=1.0):
        for y in range(max(0, int(y0)), min(self.h, int(y1) + 1)):
            for x in range(max(0, int(x0)), min(self.w, int(x1) + 1)):
                nx = min(max(x, x0 + rad), x1 - rad)
                ny = min(max(y, y0 + rad), y1 - rad)
                if (x - nx) ** 2 + (y - ny) ** 2 <= rad * rad:
                    self.blend(x, y, color, alpha)


# Palette -- warm, soft, high contrast against the cream background.
CREAM_TOP = (255, 236, 205)
CREAM_BOTTOM = (255, 214, 170)
SUN = (255, 205, 110)
GINGER = (244, 164, 96)
GINGER_DARK = (226, 138, 66)
GINGER_LIGHT = (252, 196, 138)
CREAM_FUR = (255, 240, 214)
PINK = (255, 150, 170)
PINK_DARK = (232, 110, 140)
BROWN = (120, 72, 48)
WHITE = (255, 255, 255)
GREEN = (88, 170, 120)
TEAL = (90, 170, 175)
BLANKET = (146, 196, 220)
BLANKET_DARK = (110, 165, 195)
BLANKET_LIGHT = (185, 220, 238)
YARN = (235, 90, 120)
YARN_DARK = (205, 60, 95)
RUG = (250, 225, 190)


def draw(cv):
    # Warm sky gradient.
    cv.vgrad(CREAM_TOP, CREAM_BOTTOM)

    # Soft sun glow, top left.
    for r, a in ((150, 0.35), (110, 0.45), (75, 0.6)):
        cv.disc(150, 130, r, SUN, a)

    # A few drifting clouds.
    for cx, cy, s in ((700, 110, 1.0), (640, 150, 0.7), (790, 160, 0.6),
                      (210, 250, 0.55), (120, 300, 0.45)):
        cv.ellipse(cx, cy, 70 * s, 26 * s, WHITE, 0.85)
        cv.ellipse(cx - 38 * s, cy + 8 * s, 44 * s, 20 * s, WHITE, 0.85)
        cv.ellipse(cx + 40 * s, cy + 8 * s, 46 * s, 20 * s, WHITE, 0.85)

    # Tiny sparkles / dust motes.
    for cx, cy, r in ((330, 180, 5), (560, 90, 4), (830, 320, 5),
                      (90, 480, 4), (840, 520, 4), (260, 90, 3)):
        cv.disc(cx, cy, r, (255, 190, 90), 0.9)
        cv.disc(cx, cy, r * 0.45, WHITE, 0.9)

    # Floor rug.
    cv.ellipse(450, 760, 380, 105, RUG, 1.0)
    cv.ellipse(450, 760, 330, 84, (255, 236, 208), 1.0)
    cv.ellipse(450, 760, 380, 105, (0, 0, 0), 0.0)

    # ---- Kitten body, tucked under the blanket ----
    # Tail curling out on the left.
    cv.arc(235, 640, 95, math.radians(200), math.radians(340), 46, GINGER)
    cv.arc(235, 640, 95, math.radians(200), math.radians(340), 28, GINGER_LIGHT)
    cv.disc(330, 585, 32, GINGER_LIGHT)
    cv.disc(330, 585, 26, GINGER, 0.25)

    # Body blob.
    cv.ellipse(450, 660, 205, 130, GINGER)
    cv.ellipse(450, 690, 150, 88, CREAM_FUR)

    # Stripes on the body.
    for sx, sy, ang in ((330, 600, -0.5), (380, 575, -0.3), (540, 580, 0.35),
                        (585, 610, 0.55)):
        cv.ellipse(sx, sy, 14, 42, GINGER_DARK, 0.85)

    # ---- Head ----
    hx, hy = 450, 430
    # Ears (outer, then inner pink).
    cv.triangle((hx - 150, hy - 60), (hx - 95, hy - 185), (hx - 35, hy - 95),
                GINGER)
    cv.triangle((hx + 35, hy - 95), (hx + 95, hy - 185), (hx + 150, hy - 60),
                GINGER)
    cv.triangle((hx - 128, hy - 72), (hx - 95, hy - 158), (hx - 58, hy - 92),
                PINK)
    cv.triangle((hx + 58, hy - 92), (hx + 95, hy - 158), (hx + 128, hy - 72),
                PINK)
    # Head.
    cv.disc(hx, hy, 175, GINGER)
    # Forehead stripes.
    for sx in (-70, -25, 25, 70):
        cv.ellipse(hx + sx, hy - 128, 12, 34, GINGER_DARK, 0.8)
    # Cheek fluff / muzzle.
    cv.ellipse(hx, hy + 62, 105, 68, CREAM_FUR)
    cv.ellipse(hx - 78, hy + 42, 52, 44, CREAM_FUR)
    cv.ellipse(hx + 78, hy + 42, 52, 44, CREAM_FUR)

    # ---- Face ----
    # Big round eyes with highlights.
    for ex in (hx - 72, hx + 72):
        cv.disc(ex, hy - 8, 44, WHITE)
        cv.disc(ex, hy - 4, 30, GREEN)
        cv.disc(ex, hy - 4, 16, (30, 40, 35))
        cv.disc(ex - 11, hy - 18, 10, WHITE)
        cv.disc(ex + 9, hy + 8, 4, WHITE)
    # Tiny nose.
    cv.triangle((hx - 20, hy + 52), (hx + 20, hy + 52), (hx, hy + 74), PINK_DARK)
    # Mouth: two little curves.
    cv.arc(hx - 22, hy + 78, 22, math.radians(15), math.radians(165), 5, BROWN)
    cv.arc(hx + 22, hy + 78, 22, math.radians(15), math.radians(165), 5, BROWN)
    # Blush.
    cv.ellipse(hx - 118, hy + 48, 30, 18, PINK, 0.55)
    cv.ellipse(hx + 118, hy + 48, 30, 18, PINK, 0.55)
    # Whiskers.
    for side in (-1, 1):
        for dy, tilt in ((-18, -0.28), (0, -0.05), (18, 0.18)):
            cv.thick_line(hx + side * 88, hy + 48 + dy,
                          hx + side * 178, hy + 42 + dy + tilt * 90,
                          4, (255, 250, 240), 0.9)

    # ---- Blanket draped across the bottom ----
    cv.rounded_rect(60, 690, 840, 880, 46, BLANKET)
    cv.rounded_rect(60, 690, 840, 730, 40, BLANKET_LIGHT)
    # Blanket folds.
    for fx in (170, 330, 490, 650, 790):
        cv.ellipse(fx, 800, 26, 78, BLANKET_DARK, 0.5)
    # Stitched dots along the top edge.
    for sx in range(95, 830, 46):
        cv.disc(sx, 712, 5, WHITE, 0.9)

    # ---- Front paws resting on top of the blanket edge ----
    for px in (hx - 95, hx + 95):
        cv.ellipse(px, 745, 52, 34, GINGER)
        cv.ellipse(px, 752, 38, 20, CREAM_FUR)
        for toe in (-18, 0, 18):
            cv.thick_line(px + toe, 758, px + toe, 772, 3, GINGER_DARK, 0.8)

    # ---- Yarn ball on the right, with a loose thread ----
    yx, yy = 735, 640
    cv.disc(yx, yy, 62, YARN)
    cv.disc(yx, yy, 62, YARN_DARK, 0.18)
    cv.arc(yx, yy, 46, math.radians(-70), math.radians(110), 7, YARN_DARK)
    cv.arc(yx, yy, 30, math.radians(30), math.radians(210), 7, YARN_DARK)
    cv.arc(yx, yy, 55, math.radians(140), math.radians(300), 6,
           (255, 170, 190))
    cv.disc(yx - 18, yy - 20, 8, (255, 170, 190))
    # Loose thread curling toward the kitten's paw.
    cv.arc(640, 690, 55, math.radians(20), math.radians(200), 6, YARN_DARK)
    cv.arc(585, 720, 38, math.radians(200), math.radians(380), 6, YARN_DARK)

    # Little heart floating above the kitten.
    heart_x, heart_y, s = 620, 250, 1.0
    cv.disc(heart_x - 16 * s, heart_y, 20 * s, PINK_DARK)
    cv.disc(heart_x + 16 * s, heart_y, 20 * s, PINK_DARK)
    cv.triangle((heart_x - 34 * s, heart_y + 6 * s),
                (heart_x + 34 * s, heart_y + 6 * s),
                (heart_x, heart_y + 46 * s), PINK_DARK)
    cv.disc(heart_x - 22 * s, heart_y - 6 * s, 6, (255, 190, 205))

    # Soft warm glow around the heart.
    cv.disc(heart_x, heart_y + 8, 62, (255, 190, 110), 0.18)


def png_bytes(cv):
    def chunk(kind, data):
        out = struct.pack(">I", len(data)) + kind + data
        out += struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        return out

    header = struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0)
    raw = bytearray()
    stride = cv.w * 3
    for y in range(cv.h):
        raw.append(0)
        raw += cv.px[y * stride:(y + 1) * stride]
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR")
    if not out_dir:
        out_dir = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(out_dir, exist_ok=True)
    cv = Canvas(W, H)
    draw(cv)
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as f:
        f.write(png_bytes(cv))
    print("wrote", path, cv.w, "x", cv.h)
    return 0


if __name__ == "__main__":
    sys.exit(main())
