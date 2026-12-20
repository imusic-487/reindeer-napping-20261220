#!/usr/bin/env python3
"""One wordless picture: Santa's reindeer, harness half on, fast asleep
on Christmas Eve while the sleigh waits.

Pure standard library. The scene is painted with a tiny software
rasteriser at 2x and box-downsampled to 1024x1024 for clean edges,
then encoded as a PNG by hand (zlib + struct). No randomness without
a fixed seed, no timestamps: two runs produce identical bytes.
"""

import math
import os
import struct
import zlib

S = 2            # supersampling factor
W = H = 1024     # output size


# ---------------------------------------------------------------- canvas

class Canvas:
    """An RGB framebuffer authored in 1024-space, stored at S times."""

    def __init__(self, w, h):
        self.w, self.h = w * S, h * S
        self.px = bytearray(self.w * self.h * 3)

    def _row_span(self, y, x0, x1, col, a):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        base = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        if a >= 1.0:
            self.px[base:base + n * 3] = bytes(col) * n
        else:
            px = self.px
            r, g, b = col
            ia = 1.0 - a
            for i in range(base, base + n * 3, 3):
                px[i] = int(px[i] * ia + r * a)
                px[i + 1] = int(px[i + 1] * ia + g * a)
                px[i + 2] = int(px[i + 2] * ia + b * a)

    def _blend_px(self, x, y, col, a):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            if a >= 1.0:
                self.px[i:i + 3] = bytes(col)
            else:
                ia = 1.0 - a
                self.px[i] = int(self.px[i] * ia + col[0] * a)
                self.px[i + 1] = int(self.px[i + 1] * ia + col[1] * a)
                self.px[i + 2] = int(self.px[i + 2] * ia + col[2] * a)

    def vgradient(self, top, bottom, y0=0, y1=H):
        for yy in range(y0, y1):
            t = (yy - y0) / max(1, (y1 - y0 - 1))
            col = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
            for dy in range(S):
                self._row_span(yy * S + dy, 0, self.w - 1, col, 1.0)

    def ellipse(self, cx, cy, rx, ry, col, a=1.0, rot=0.0):
        cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
        if rot == 0.0:
            for y in range(int(cy - ry), int(cy + ry) + 1):
                t = (y - cy) / ry
                if abs(t) > 1.0:
                    continue
                dx = rx * math.sqrt(1.0 - t * t)
                self._row_span(y, int(cx - dx), int(cx + dx), col, a)
        else:
            ca, sa = math.cos(rot), math.sin(rot)
            ext = math.sqrt(rx * rx + ry * ry)
            for y in range(int(cy - ext), int(cy + ext) + 1):
                for x in range(int(cx - ext), int(cx + ext) + 1):
                    dx, dy = x - cx, y - cy
                    u = (dx * ca + dy * sa) / rx
                    v = (-dx * sa + dy * ca) / ry
                    if u * u + v * v <= 1.0:
                        self._blend_px(x, y, col, a)

    def circle(self, cx, cy, r, col, a=1.0):
        self.ellipse(cx, cy, r, r, col, a)

    def poly(self, pts, col, a=1.0):
        pts = [(x * S, y * S) for x, y in pts]
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            xs = []
            n = len(pts)
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._row_span(y, int(xs[i]), int(xs[i + 1]), col, a)

    def line(self, p, q, w, col, a=1.0):
        """A capsule (thick line with round caps)."""
        x1, y1 = p[0] * S, p[1] * S
        x2, y2 = q[0] * S, q[1] * S
        r = w * S / 2.0
        dx, dy = x2 - x1, y2 - y1
        ln2 = dx * dx + dy * dy or 1.0
        for y in range(int(min(y1, y2) - r), int(max(y1, y2) + r) + 1):
            for x in range(int(min(x1, x2) - r), int(max(x1, x2) + r) + 1):
                t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / ln2))
                ex, ey = x1 + t * dx - x, y1 + t * dy - y
                if ex * ex + ey * ey <= r * r:
                    self._blend_px(x, y, col, a)

    def polyline(self, pts, w, col, a=1.0):
        for i in range(len(pts) - 1):
            self.line(pts[i], pts[i + 1], w, col, a)
        for p in pts:
            self.circle(p[0], p[1], w / 2.0, col, a)

    def arc(self, cx, cy, rx, ry, a0, a1, w, col, a=1.0, rot=0.0):
        steps = max(8, int(abs(a1 - a0) * max(rx, ry) / 6))
        ca, sa = math.cos(rot), math.sin(rot)
        pts = []
        for i in range(steps + 1):
            t = a0 + (a1 - a0) * i / steps
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
        self.polyline(pts, w, col, a)

    def bezier_pts(self, p0, p1, p2, p3, steps=40):
        pts = []
        for i in range(steps + 1):
            t = i / steps
            u = 1.0 - t
            x = u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0]
            y = u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]
            pts.append((x, y))
        return pts

    def bezier(self, p0, p1, p2, p3, w, col, a=1.0):
        self.polyline(self.bezier_pts(p0, p1, p2, p3), w, col, a)

    def rect_rot(self, cx, cy, w, h, ang, col, a=1.0):
        ca, sa = math.cos(ang), math.sin(ang)
        pts = []
        for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
            pts.append((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
        self.poly(pts, col, a)
        return pts

    def ellipse_o(self, cx, cy, rx, ry, fill, outline, ow=5, a=1.0, rot=0.0):
        self.ellipse(cx, cy, rx, ry, fill, a, rot)
        if outline is not None:
            self.arc(cx, cy, rx, ry, 0, 2 * math.pi, ow, outline, a, rot)


# ---------------------------------------------------------------- palette

INK = (52, 40, 52)          # picture-book outline
SKY_TOP = (16, 30, 70)
SKY_LOW = (64, 100, 150)
HILL_FAR = (40, 66, 110)
HILL_NEAR = (56, 90, 134)
SNOW = (228, 240, 252)
SNOW_SHADE = (198, 218, 242)
SHADOW = (158, 188, 226)
PINE = (24, 68, 60)
PINE_DARK = (16, 50, 48)
TRUNK = (76, 50, 34)
MOON = (250, 238, 200)
DEER = (170, 112, 70)
DEER_DARK = (132, 82, 48)
DEER_LIGHT = (196, 140, 92)
CREAM = (240, 220, 188)
MUZZLE = (244, 226, 198)
ANTLER = (202, 164, 112)
ANTLER_DARK = (146, 108, 66)
HOOF = (72, 50, 38)
NOSE = (220, 42, 46)
RED = (200, 38, 46)
RED_DARK = (152, 28, 36)
SLEIGH = (182, 34, 42)
SLEIGH_DARK = (140, 26, 34)
GOLD = (242, 190, 66)
GOLD_DARK = (198, 146, 38)
FUR = (250, 249, 246)
SKIN = (247, 200, 162)
BEARD = (246, 246, 242)
BELT = (54, 42, 38)
TEAL = (40, 144, 142)
PURPLE = (132, 88, 172)
GREEN = (52, 140, 76)
PINK = (244, 160, 150)
BUBBLE = (196, 226, 250)


class Lcg:
    """Tiny deterministic generator for stars and snowfall."""

    def __init__(self, seed):
        self.state = seed

    def next(self):
        self.state = (self.state * 1103515245 + 12345) & 0x7FFFFFFF
        return self.state / 0x7FFFFFFF


# ---------------------------------------------------------------- helpers

def sparkle(c, x, y, r, col=(255, 246, 214)):
    c.poly([(x, y - r), (x + r * 0.22, y - r * 0.22), (x + r, y),
            (x + r * 0.22, y + r * 0.22), (x, y + r),
            (x - r * 0.22, y + r * 0.22), (x - r, y),
            (x - r * 0.22, y - r * 0.22)], col, 0.9)


def pine(c, x, base_y, h, col=PINE):
    w = h * 0.42
    c.rect_rot(x, base_y - h * 0.04, h * 0.07, h * 0.12, 0, TRUNK)
    for i, (fy, fw) in enumerate(((0.0, 1.0), (0.30, 0.78), (0.56, 0.54))):
        ty = base_y - h * (0.10 + fy) - h * 0.46
        by = base_y - h * (0.10 + fy)
        c.poly([(x - w * fw / 2, by), (x + w * fw / 2, by), (x, ty)], col)
        # snow dusting on each tier's shoulders
        c.poly([(x - w * fw * 0.30, by - h * 0.10), (x - w * fw * 0.06, by - h * 0.10),
                (x - w * fw * 0.18, by - h * 0.20)], SNOW, 0.85)
        c.poly([(x + w * fw * 0.06, by - h * 0.10), (x + w * fw * 0.30, by - h * 0.10),
                (x + w * fw * 0.18, by - h * 0.20)], SNOW, 0.85)
    c.circle(x, base_y - h * 1.02, h * 0.035, SNOW, 0.9)


def gift(c, cx, cy, w, h, box, ribbon, ang=0.0):
    pts = c.rect_rot(cx, cy, w, h, ang, box)
    c.polyline(pts + [pts[0]], 4, INK, 0.55)
    ca, sa = math.cos(ang), math.sin(ang)

    def rot(dx, dy):
        return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)

    c.poly([rot(-w * 0.09, -h / 2), rot(w * 0.09, -h / 2),
            rot(w * 0.09, h / 2), rot(-w * 0.09, h / 2)], ribbon)
    c.poly([rot(-w / 2, -h * 0.09), rot(w / 2, -h * 0.09),
            rot(w / 2, h * 0.09), rot(-w / 2, h * 0.09)], ribbon)
    # bow: two loops and a knot on top
    bx, by = rot(0, -h / 2)
    c.ellipse(bx - w * 0.14, by - h * 0.10, w * 0.16, h * 0.13, ribbon, 1.0, ang - 0.5)
    c.ellipse(bx + w * 0.14, by - h * 0.10, w * 0.16, h * 0.13, ribbon, 1.0, ang + 0.5)
    c.circle(bx, by - h * 0.08, w * 0.075, ribbon)


def bell(c, x, y, r):
    c.circle(x, y, r, GOLD)
    c.arc(x, y, r, r, 0, 2 * math.pi, 3, GOLD_DARK)
    c.line((x - r * 0.62, y + r * 0.34), (x + r * 0.62, y + r * 0.34), 3.5, GOLD_DARK)
    c.circle(x, y + r * 0.34, r * 0.20, GOLD_DARK)
    c.circle(x - r * 0.36, y - r * 0.40, r * 0.26, (255, 240, 190))


# ---------------------------------------------------------------- scenery

def background(c):
    c.vgradient(SKY_TOP, SKY_LOW)
    rng = Lcg(20261220)
    for _ in range(150):
        x, y = rng.next() * W, rng.next() * 560
        r = 1.2 + rng.next() * 2.2
        c.circle(x, y, r, (255, 250, 230), 0.35 + rng.next() * 0.6)
    for x, y, r in ((120, 110, 15), (430, 80, 12), (610, 210, 13),
                    (300, 260, 10), (955, 330, 11), (70, 360, 10)):
        sparkle(c, x, y, r)

    # big warm moon, top right, with a soft halo
    for r, a in ((168, 0.05), (146, 0.07), (128, 0.09), (112, 0.12), (100, 0.16)):
        c.circle(862, 158, r, MOON, a)
    # faint aurora ribbons drifting over the rooftops of the world
    for dy, col, a in ((0, (64, 232, 178), 0.13), (30, (84, 214, 224), 0.10),
                       (60, (150, 160, 250), 0.07)):
        band = (c.bezier_pts((-40, 196 + dy), (240, 104 + dy), (520, 228 + dy),
                             (800, 116 + dy), 40)
                + c.bezier_pts((800, 158 + dy), (520, 270 + dy), (240, 146 + dy),
                               (-40, 238 + dy), 40))
        c.poly(band, col, a)
    c.circle(862, 158, 86, MOON)
    c.arc(862, 158, 86, 86, 0, 2 * math.pi, 4, (232, 214, 168))
    for x, y, r in ((832, 128, 15), (892, 188, 19), (848, 196, 10), (898, 116, 9)):
        c.circle(x, y, r, (238, 222, 182), 0.8)
    # a sleepy crescent shadow so the moon itself looks drowsy
    c.arc(838, 150, 26, 15, math.radians(15), math.radians(165), 6, (206, 188, 146))

    # rolling hills, then the snowfield
    far = [(x, 600 - 46 * math.sin(x / 210.0) - 20 * math.sin(x / 83.0 + 2.0))
           for x in range(0, W + 32, 32)]
    c.poly(far + [(W, H), (0, H)], HILL_FAR)
    near = [(x, 648 - 34 * math.sin(x / 260.0 + 1.2) - 12 * math.sin(x / 97.0))
            for x in range(0, W + 32, 32)]
    c.poly(near + [(W, H), (0, H)], HILL_NEAR)
    ground = [(x, 700 - 40 * math.sin(x / 340.0 + 0.4) - 10 * math.sin(x / 121.0 + 1.0))
              for x in range(0, W + 32, 32)]
    c.poly(ground + [(W, H), (0, H)], SNOW)
    # gentle drifts
    c.ellipse(180, 990, 320, 66, SNOW_SHADE, 0.55)
    c.ellipse(880, 1006, 300, 58, SNOW_SHADE, 0.5)
    c.ellipse(560, 726, 210, 30, SNOW_SHADE, 0.45)

    # pines framing the clearing
    pine(c, 26, 712, 330, PINE_DARK)
    pine(c, 86, 700, 210, PINE)
    pine(c, 996, 724, 360, PINE_DARK)
    pine(c, 560, 668, 120, PINE)
    pine(c, 612, 676, 86, PINE_DARK)
    # a few warm bauble dots on the near pines
    rng2 = Lcg(777)
    for cx, cy, spread in ((40, 520, 46), (984, 540, 50)):
        for _ in range(9):
            x = cx + (rng2.next() - 0.5) * spread
            y = cy + (rng2.next() - 0.5) * 210
            c.circle(x, y, 4.5, (255, 196, 92), 0.95)


def sleigh(c):
    """The loaded sleigh, parked and waiting at the right."""
    c.ellipse(845, 706, 168, 24, SHADOW, 0.55)

    # gifts first, piled behind the sleigh's back panel
    gift(c, 806, 492, 92, 78, PURPLE, GOLD, -0.10)
    gift(c, 918, 462, 80, 68, TEAL, (244, 150, 170), 0.12)
    # the big green sack, tied at the top
    c.ellipse_o(872, 522, 88, 74, GREEN, (36, 104, 56), 5)
    c.poly([(842, 466), (902, 466), (886, 430), (858, 430)], GREEN)
    c.ellipse(856, 424, 20, 12, GREEN, 1.0, -0.6)
    c.ellipse(890, 424, 20, 12, GREEN, 1.0, 0.6)
    c.circle(872, 434, 13, (36, 104, 56))
    c.polyline([(844, 462), (900, 462)], 9, GOLD_DARK)
    c.ellipse(830, 500, 34, 46, (76, 168, 96), 0.55, 0.4)
    # a candy cane poking out of the sack
    cane = [(916, 500), (930, 448), (936, 416)]
    cane += [(936 + 20 * math.sin(t), 398 + 18 * (1 - math.cos(t)))
             for t in (0.5, 1.0, 1.5, 2.0, 2.5)]
    c.polyline(cane, 15, FUR)
    for p in cane[::2]:
        c.circle(p[0], p[1], 7.5, RED, 0.9)

    # runners with the classic curled front (front faces the reindeer)
    for dy, col in ((16, GOLD_DARK), (0, GOLD)):
        pts = [(724, 700 + dy), (850, 706 + dy), (972, 700 + dy)]
        c.polyline(pts, 9, col)
    curl = [(724 + 34 * math.cos(t), 664 + 34 * math.sin(t))
            for t in [math.radians(a) for a in range(90, 430, 24)]]
    c.polyline(curl, 9, GOLD)
    c.circle(curl[-1][0], curl[-1][1], 7, GOLD)
    for x in (770, 856, 936):
        c.line((x, 700), (x - 8, 646), 8, GOLD_DARK)

    # body: high curled back at the right sweeping down to the front
    body = (c.bezier_pts((706, 600), (712, 648), (760, 662), (838, 660), 18)
            + c.bezier_pts((838, 660), (936, 658), (978, 612), (976, 528), 18)
            + c.bezier_pts((976, 528), (975, 478), (946, 452), (916, 462), 14)
            + c.bezier_pts((916, 462), (946, 486), (940, 528), (906, 552), 14)
            + c.bezier_pts((906, 552), (830, 592), (752, 596), (706, 600), 18))
    c.poly(body, SLEIGH)
    c.polyline(body + [body[0]], 5, SLEIGH_DARK)
    # gold trim following the top edge, and a darker inset panel
    trim = (c.bezier_pts((712, 596), (800, 588), (880, 556), (912, 546), 20)
            + c.bezier_pts((912, 546), (942, 522), (948, 488), (920, 466), 14))
    c.polyline(trim, 7, GOLD)
    panel = (c.bezier_pts((748, 612), (830, 622), (916, 606), (940, 556), 16)
             + c.bezier_pts((940, 556), (880, 588), (800, 600), (748, 612), 16))
    c.poly(panel, SLEIGH_DARK, 0.75)
    for x, y in ((796, 604), (856, 600), (908, 584)):
        sparkle(c, x, y, 9, GOLD)

    # lantern hanging at the front, still lit, still waiting
    c.circle(700, 616, 52, (255, 214, 120), 0.28)
    c.circle(700, 616, 32, (255, 224, 150), 0.35)
    c.line((706, 584), (700, 596), 5, GOLD_DARK)
    c.rect_rot(700, 618, 30, 40, 0, GOLD_DARK)
    c.rect_rot(700, 618, 20, 30, 0, (255, 226, 150))
    c.circle(700, 618, 7, (255, 248, 210))
    c.ellipse(706, 712, 66, 13, (255, 220, 150), 0.35)


def santa(c):
    """Santa beside the sleigh: arms crossed, toe tapping, sighing."""
    x = 624
    c.ellipse(x + 4, 730, 76, 15, SHADOW, 0.55)

    # legs: one planted, one toe-tapping with the heel up
    c.line((x - 22, 640), (x - 30, 706), 34, RED_DARK)
    c.line((x + 26, 640), (x + 44, 688), 34, RED_DARK)
    c.ellipse(x - 32, 696, 21, 13, FUR)                       # cuffs
    c.ellipse(x + 46, 680, 20, 12, FUR, 1.0, 0.5)
    c.poly([(x - 54, 706), (x - 8, 706), (x - 8, 728), (x - 62, 728),
            (x - 62, 714)], BELT)                             # planted boot
    c.ellipse(x - 58, 720, 12, 9, BELT)
    c.poly([(x + 30, 684), (x + 66, 700), (x + 84, 726), (x + 52, 730),
            (x + 38, 706)], BELT)                             # tapping boot
    for r in (20, 34):                                        # tap motion arcs
        c.arc(x + 82, 724, r, r * 0.62, math.radians(-58), math.radians(38),
              4.5, (120, 150, 190), 0.85)

    # coat
    c.ellipse_o(x, 592, 64, 82, RED, RED_DARK, 5)
    c.poly([(x - 13, 528), (x + 13, 528), (x + 15, 668), (x - 15, 668)], FUR)
    c.arc(x, 656, 58, 30, math.radians(8), math.radians(172), 15, FUR)
    c.rect_rot(x, 624, 112, 24, 0, BELT)
    c.rect_rot(x, 624, 34, 28, 0, GOLD)
    c.rect_rot(x, 624, 20, 16, 0, BELT)

    # beard and face
    beard = (c.bezier_pts((x - 46, 492), (x - 58, 556), (x - 30, 596), (x, 600), 16)
             + c.bezier_pts((x, 600), (x + 32, 596), (x + 58, 552), (x + 46, 492), 16)
             + [(x + 30, 472), (x - 30, 472)])
    c.poly(beard, BEARD)
    c.polyline(beard + [beard[0]], 4, (206, 212, 220))
    c.circle(x, 478, 42, SKIN)
    c.ellipse(x - 30, 512, 26, 20, BEARD, 1.0, 0.5)           # moustache
    c.ellipse(x + 30, 512, 26, 20, BEARD, 1.0, -0.5)
    c.circle(x - 2, 500, 11, (240, 150, 130))                 # nose
    c.ellipse(x - 32, 498, 12, 8, PINK, 0.75)                 # cheeks
    c.ellipse(x + 30, 498, 12, 8, PINK, 0.75)
    # eyes slid sideways toward the reindeer, one brow raised
    for ex in (x - 18, x + 16):
        c.ellipse(ex, 480, 10, 11, FUR)
        c.circle(ex - 4, 482, 4.6, INK)
    c.arc(x - 18, 458, 13, 8, math.radians(195), math.radians(335), 5, BEARD)
    c.arc(x + 16, 452, 13, 8, math.radians(195), math.radians(335), 5, BEARD)
    # hat, flopped to one side
    hat = (c.bezier_pts((x - 44, 452), (x - 40, 398), (x + 6, 378), (x + 44, 398), 16)
           + c.bezier_pts((x + 44, 398), (x + 76, 414), (x + 78, 448), (x + 62, 470), 12)
           + [(x + 44, 452)])
    c.poly(hat, RED)
    c.polyline(hat + [hat[0]], 4, RED_DARK)
    c.circle(x + 62, 478, 17, FUR)                            # pompom
    c.rect_rot(x, 452, 96, 26, -0.03, FUR)                    # brim
    c.arc(x, 452, 48, 13, 0, 2 * math.pi, 3, (214, 220, 228))

    # crossed arms over the beard's tip: the universal "I'm waiting"
    c.line((x - 54, 544), (x + 42, 608), 42, RED_DARK)
    c.line((x + 54, 544), (x - 42, 608), 42, RED_DARK)
    c.line((x - 54, 544), (x + 42, 608), 34, RED)
    c.line((x + 54, 544), (x - 42, 608), 34, RED)
    c.circle(x + 48, 612, 12, FUR)                            # cuffs
    c.circle(x - 48, 612, 12, FUR)
    c.circle(x + 56, 600, 11, SKIN)                           # hands tucked in
    c.circle(x - 56, 600, 11, SKIN)

    # an exasperated sigh drifting toward the reindeer
    for px, py, r, a in ((x - 62, 514, 10, 0.8), (x - 84, 508, 14, 0.55),
                         (x - 112, 504, 19, 0.36)):
        c.circle(px, py, r, (240, 248, 255), a)


# ---------------------------------------------------------------- reindeer

def antler(c, base, lean, scale):
    """One branching antler: dark under-stroke, then the bone colour."""
    bx, by = base
    beam = [(bx, by),
            (bx + lean * 26 * scale, by - 74 * scale),
            (bx + lean * 66 * scale, by - 138 * scale),
            (bx + lean * 118 * scale, by - 186 * scale)]
    tines = [
        [(bx + lean * 10 * scale, by - 34 * scale),
         (bx - lean * 30 * scale, by - 78 * scale),
         (bx - lean * 44 * scale, by - 122 * scale)],
        [(bx + lean * 40 * scale, by - 104 * scale),
         (bx + lean * 30 * scale, by - 160 * scale),
         (bx + lean * 34 * scale, by - 206 * scale)],
        [(bx + lean * 80 * scale, by - 152 * scale),
         (bx + lean * 96 * scale, by - 204 * scale),
         (bx + lean * 118 * scale, by - 238 * scale)],
    ]
    for pts, w in [(beam, 17)] + [(t, 12) for t in tines]:
        c.polyline(pts, w * scale + 6, ANTLER_DARK)
    for pts, w in [(beam, 17)] + [(t, 12) for t in tines]:
        c.polyline(pts, w * scale, ANTLER)


def reindeer(c):
    """The star: sprawled asleep in the foreground, head on a gift."""
    c.ellipse(330, 918, 308, 44, SHADOW, 0.6)

    # the gift it is using as a pillow (drawn before the head)
    gift(c, 138, 902, 196, 104, TEAL, GOLD, -0.04)

    # far-side legs, darker, already tucked in for the night
    c.line((268, 856), (150, 902), 36, DEER_DARK)
    c.ellipse(128, 906, 26, 15, HOOF, 1.0, 0.15)
    c.ellipse(498, 856, 76, 54, DEER_DARK, 1.0, 0.25)
    c.line((528, 884), (622, 908), 34, DEER_DARK)
    c.ellipse(642, 910, 25, 14, HOOF, 1.0, -0.1)

    # tail, one contented flick of cream
    c.ellipse_o(556, 706, 30, 46, DEER, DEER_DARK, 4, 1.0, -0.55)
    c.ellipse(566, 726, 17, 28, CREAM, 1.0, -0.55)

    # body: a big warm loaf of a reindeer
    c.ellipse_o(348, 780, 228, 130, DEER, DEER_DARK, 6)
    c.ellipse(452, 716, 128, 66, DEER_LIGHT, 0.5, -0.25)
    c.ellipse(330, 844, 178, 64, CREAM, 0.95)                 # pale belly
    for x, y, r in ((470, 762, 15), (512, 800, 11), (428, 806, 9)):
        c.circle(x, y, r, CREAM, 0.5)                         # faint spots

    # near hind leg stretched out behind, utterly relaxed
    c.ellipse_o(478, 826, 88, 64, DEER, DEER_DARK, 5, 1.0, 0.2)
    c.line((512, 880), (614, 914), 38, DEER)
    c.ellipse_o(638, 916, 28, 16, HOOF, INK, 3, 1.0, -0.08)
    # near front leg reaching forward along the snow
    c.line((252, 850), (118, 904), 40, DEER)
    c.ellipse_o(94, 908, 28, 16, HOOF, INK, 3, 1.0, 0.12)

    # neck and head, sunk into the gift pillow
    c.ellipse(196, 764, 96, 88, DEER, 1.0, -0.35)
    # the collar half of the harness, already on and belled
    c.arc(228, 796, 88, 94, math.radians(-64), math.radians(198), 30, RED)
    c.arc(228, 796, 103, 109, math.radians(-58), math.radians(192), 4, RED_DARK)
    c.arc(228, 796, 73, 79, math.radians(-58), math.radians(192), 4, RED_DARK)
    antler(c, (216, 724), 1.0, 0.92)                          # far antler
    c.ellipse_o(158, 798, 94, 80, DEER, DEER_DARK, 6)
    c.ellipse(196, 742, 52, 36, DEER_LIGHT, 0.55, -0.4)       # forehead sheen
    # flopped ear
    c.ellipse_o(246, 742, 46, 20, DEER, DEER_DARK, 4, 1.0, 0.55)
    c.ellipse(248, 744, 28, 10, PINK, 0.85, 0.55)
    antler(c, (140, 730), -0.85, 1.05)                        # near antler

    # muzzle and the famous glowing nose
    c.ellipse_o(92, 842, 60, 45, MUZZLE, DEER_DARK, 4)
    c.circle(46, 830, 44, NOSE, 0.22)                         # glow
    c.circle(46, 830, 30, NOSE, 0.30)
    c.ellipse_o(46, 830, 27, 25, NOSE, (160, 24, 30), 4)
    c.circle(36, 819, 8, (255, 170, 160))
    c.arc(96, 856, 26, 15, math.radians(18), math.radians(120), 5, DEER_DARK)
    c.circle(78, 838, 4, DEER_DARK)                           # nostril

    # shut eye with lashes, relaxed brow, rosy cheek: pure contentment
    c.arc(158, 792, 27, 17, math.radians(12), math.radians(168), 7, INK)
    for ang in (38, 72, 108):
        t = math.radians(ang)
        ex, ey = 158 + 27 * math.cos(t), 792 + 17 * math.sin(t)
        c.line((ex, ey), (ex + 7 * math.cos(t), ey + 9), 4.5, INK)
    c.arc(158, 758, 30, 14, math.radians(200), math.radians(330), 6, DEER_DARK)
    c.ellipse(196, 838, 24, 15, PINK, 0.8)
    # a small breath puff at the nose
    c.circle(18, 806, 12, (240, 248, 255), 0.55)
    c.circle(30, 788, 9, (240, 248, 255), 0.45)


def harness(c):
    """Half on: collar and one strap buckled, the other dragging loose."""
    # slack reins trailing across the snow from collar to sleigh
    for dy, col in ((0, (104, 62, 44)), (14, (88, 52, 38))):
        pts = (c.bezier_pts((292, 838 + dy), (400, 946 + dy), (540, 952 + dy),
                            (612, 876 + dy), 30)
               + c.bezier_pts((612, 876 + dy), (664, 812 + dy), (692, 736),
                              (702, 676), 30))
        c.polyline(pts, 6.5, col)
    c.circle(702, 672, 8, GOLD_DARK)                          # rein hook
    # bells along the collar's lower edge
    for ang in (24, 58, 92, 126):
        t = math.radians(ang)
        bell(c, 228 + 88 * math.cos(t), 796 + 94 * math.sin(t) + 12, 15)

    # the body strap that made it: buckled across the ribs
    strap = c.bezier_pts((318, 664), (292, 760), (300, 840), (336, 896), 26)
    c.polyline(strap, 32, RED)
    c.polyline(c.bezier_pts((302, 664), (276, 760), (284, 840), (320, 896), 26),
               4, RED_DARK)
    c.polyline(c.bezier_pts((334, 664), (308, 760), (316, 840), (352, 896), 26),
               4, RED_DARK)
    c.rect_rot(306, 782, 44, 40, 0.10, GOLD)                   # buckle, done up
    c.rect_rot(306, 782, 28, 24, 0.10, RED_DARK)
    c.line((306, 766), (306, 798), 6, GOLD_DARK)
    for x, y in ((300, 716), (312, 848)):
        bell(c, x, y, 14)

    # the strap that didn't: unbuckled, flopped down, dragging in the snow
    loose = (c.bezier_pts((352, 806), (404, 884), (452, 928), (522, 936), 26)
             + c.bezier_pts((522, 936), (566, 942), (590, 932), (612, 940), 16))
    c.polyline(loose, 27, RED)
    c.polyline([(x, y - 13) for x, y in loose], 4, RED_DARK, 0.8)
    c.polyline([(x, y + 13) for x, y in loose], 4, RED_DARK, 0.8)
    for x, y in ((428, 906), (500, 930)):
        bell(c, x, y + 6, 13)
    # its open buckle lying in the snow, pin up, waiting for nobody
    c.rect_rot(640, 938, 52, 40, -0.18, GOLD)
    c.rect_rot(640, 938, 34, 24, -0.18, SNOW)
    c.line((640, 938), (664, 914), 7, GOLD_DARK)
    c.circle(640, 938, 6, GOLD_DARK)
    # and the tiny Santa hat, slipped sideways, slipped sideways over one antler
    hat = (c.bezier_pts((182, 706), (212, 656), (264, 646), (296, 678), 14)
           + c.bezier_pts((296, 678), (318, 702), (310, 734), (288, 748), 10)
           + [(250, 720), (210, 726)])
    c.poly(hat, RED)
    c.polyline(hat + [hat[0]], 4, RED_DARK)
    c.rect_rot(218, 714, 92, 24, 0.22, FUR)
    c.circle(292, 756, 16, FUR)

    # strap holes trailing to the tip
    for x, y in ((540, 938), (566, 936), (590, 938)):
        c.circle(x, y, 4, RED_DARK)


def alarm_clock(c):
    """Ringing its bells off beside the reindeer's head. Ignored."""
    x, y = 276, 940
    c.ellipse(x, y + 40, 44, 10, SHADOW, 0.55)
    for sgn in (-1, 1):                                       # bells + ring arcs
        c.ellipse_o(x + sgn * 30, y - 40, 20, 14, GOLD, GOLD_DARK, 3, 1.0, sgn * 0.5)
        c.line((x + sgn * 14, y - 28), (x + sgn * 30, y - 44), 5, GOLD_DARK)
        for r in (26, 40):
            a0, a1 = (200, 300) if sgn < 0 else (240, 340)
            c.arc(x + sgn * 34, y - 42, r, r, math.radians(a0), math.radians(a1),
                  4.5, (120, 150, 190), 0.9)
    c.line((x - 22, y + 30), (x - 32, y + 46), 7, GOLD_DARK)  # feet
    c.line((x + 22, y + 30), (x + 32, y + 46), 7, GOLD_DARK)
    c.ellipse_o(x, y, 40, 40, (252, 248, 238), RED, 9)
    for k in range(12):                                       # hour dots
        t = k * math.pi / 6
        c.circle(x + 30 * math.sin(t), y - 30 * math.cos(t), 2.6, INK)
    # hands at five to midnight: the biggest night of the year
    c.line((x, y), (x - 4, y - 24), 6, INK)
    c.line((x, y), (x + 20, y - 12), 5, INK)
    c.circle(x, y, 5, RED)


def sleep_bubbles(c):
    """Dreams rising from the reindeer's head, no letters required."""
    trail = ((128, 690, 13), (176, 622, 19), (238, 542, 27), (318, 452, 40))
    for x, y, r in trail:
        c.circle(x, y, r, BUBBLE, 0.55)
        c.arc(x, y, r, r, 0, 2 * math.pi, 4, (240, 250, 255), 0.9)
        c.circle(x - r * 0.38, y - r * 0.42, r * 0.22, (255, 255, 255), 0.95)
    # in the biggest bubble: a crescent moon and a star, fast asleep too
    x, y, r = trail[-1]
    c.circle(x - 4, y + 2, 19, MOON)
    c.circle(x + 6, y - 4, 16, BUBBLE, 0.92)
    sparkle(c, x + 18, y + 12, 10, (255, 240, 190))
    c.arc(x - 12, y + 4, 7, 4.5, math.radians(15), math.radians(165), 3.5,
          (206, 188, 146))


def snowfall(c):
    rng = Lcg(1225)
    for _ in range(130):
        x, y = rng.next() * W, rng.next() * H
        r = 2.0 + rng.next() * 4.0
        c.circle(x, y, r, (255, 255, 255), 0.25 + rng.next() * 0.55)


# ---------------------------------------------------------------- output

def render():
    c = Canvas(W, H)
    background(c)
    sleigh(c)
    santa(c)
    reindeer(c)
    harness(c)
    alarm_clock(c)
    sleep_bubbles(c)
    snowfall(c)
    return c


def downsample(c):
    """Box-average the 2x framebuffer down to 1024x1024 RGB bytes."""
    src, sw = c.px, c.w
    out = bytearray(W * H * 3)
    for y in range(H):
        r0 = (2 * y) * sw * 3
        r1 = r0 + sw * 3
        base = y * W * 3
        for x in range(W):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            o = base + 3 * x
            out[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3] + 2) >> 2
            out[o + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4] + 2) >> 2
            out[o + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5] + 2) >> 2
    return bytes(out)


def png_bytes(rgb):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def main():
    data = png_bytes(downsample(render()))
    candidates = []
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR")
    if out_dir:
        candidates.append(os.path.join(out_dir, "entry.png"))
    candidates.append("/output/entry.png")
    candidates.append("entry.png")
    for path in candidates:
        try:
            with open(path, "wb") as fh:
                fh.write(data)
            return
        except OSError:
            continue
    raise SystemExit("could not write entry.png anywhere")


if __name__ == "__main__":
    main()
