#!/usr/bin/env python3
"""Brewed to Perfection: a sleepy owl barista's first latte art.

One frozen, cozy storybook moment, drawn with nothing but the standard
library: a tiny owl, up far too early for the morning shift, stands on a
stack of cookbooks on the cafe counter so it can reach over an oversized
coral mug. One eye is still half-shut, the other is wide with effort,
the milk pitcher trembles, and the foam heart it has poured is gloriously
crooked -- one lobe huge, the tip drooping sideways, a splatter on its
cheek to prove it tried. Deterministic: same bytes on every run.
"""

import math
import os
import struct
import zlib

OUT_W = 1024
OUT_H = 1024
SS = 2                      # supersample factor, box-downsampled at the end
W = OUT_W * SS
H = OUT_H * SS


def C(hex_text):
    """'#rrggbb' -> (r, g, b) tuple."""
    h = hex_text.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


# ---- palette -------------------------------------------------------------
INK = C("#46302a")          # warm brown outline
WALL_TOP = C("#f9e7c8")
WALL_BOT = C("#f0c491")
WAINSCOT = C("#c98a5e")
WOOD_DARK = C("#8a5a3b")
WOOD = C("#a9744a")
WOOD_LIGHT = C("#c08d5c")
SUN = C("#ffd873")
SKY = C("#bfe3e0")
CURTAIN = C("#d97b5f")
BOARD = C("#33544c")
CHALK = C("#e9f2e4")
OWL = C("#b5763f")
OWL_DARK = C("#96592c")
OWL_DEEP = C("#7c4823")
CREAM = C("#fdf3dd")
BELLY = C("#f7e3bc")
CHEEK = C("#f2a18c")
BEAK = C("#e8973e")
APRON = C("#7fa08a")
APRON_DARK = C("#64836f")
APRON_LIGHT = C("#9dbba6")
MUG = C("#d95f4b")
MUG_DARK = C("#b84a38")
MUG_LIGHT = C("#ec8570")
LATTE = C("#c98d55")
LATTE_DARK = C("#a96f3d")
FOAM = C("#fff6e3")
STEEL = C("#c9d4d8")
STEEL_DARK = C("#93a7ad")
MILK = C("#fffaf0")
TEAL_BOOK = C("#2f7f7a")
RED_BOOK = C("#b84a4a")
GOLD = C("#e8b64c")


class Canvas:
    """RGB canvas in supersampled space; all drawing coords are in the
    final 1024x1024 space and scaled here."""

    def __init__(self):
        self.px = bytearray(W * H * 3)

    def _span(self, y, x0, x1, colour):
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        start = (y * W + x0) * 3
        self.px[start:start + (x1 - x0 + 1) * 3] = bytes(colour) * (x1 - x0 + 1)

    def _blend_span(self, y, x0, x1, colour, alpha):
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        inv = 1.0 - alpha
        base = (y * W + x0) * 3
        for i in range(x0, x1 + 1):
            o = base + (i - x0) * 3
            self.px[o] = round(self.px[o] * inv + colour[0] * alpha)
            self.px[o + 1] = round(self.px[o + 1] * inv + colour[1] * alpha)
            self.px[o + 2] = round(self.px[o + 2] * inv + colour[2] * alpha)

    def rect(self, x, y, w, h, colour, alpha=1.0):
        x0, y0 = round(x * SS), round(y * SS)
        x1, y1 = round((x + w) * SS) - 1, round((y + h) * SS) - 1
        for yy in range(y0, y1 + 1):
            if alpha >= 1.0:
                self._span(yy, x0, x1, colour)
            else:
                self._blend_span(yy, x0, x1, colour, alpha)

    def vgradient(self, x, y, w, h, top, bottom):
        rows = round(h * SS)
        for i in range(rows):
            colour = mix(top, bottom, i / max(1, rows - 1))
            yy = round(y * SS) + i
            self._span(yy, round(x * SS), round((x + w) * SS) - 1, colour)

    def ellipse(self, cx, cy, rx, ry, colour, alpha=1.0):
        y0 = round((cy - ry) * SS)
        y1 = round((cy + ry) * SS)
        for yy in range(y0, y1 + 1):
            t = ((yy / SS) - cy) / ry
            if abs(t) > 1.0:
                continue
            half = rx * math.sqrt(max(0.0, 1.0 - t * t))
            x0 = round((cx - half) * SS)
            x1 = round((cx + half) * SS)
            if alpha >= 1.0:
                self._span(yy, x0, x1, colour)
            else:
                self._blend_span(yy, x0, x1, colour, alpha)

    def circle(self, cx, cy, r, colour, alpha=1.0):
        self.ellipse(cx, cy, r, r, colour, alpha)

    def ring(self, cx, cy, rx, ry, width, colour):
        """Ellipse outline drawn as two nested ellipses is wrong for thick
        strokes, so stamp small discs along the parametric curve instead."""
        steps = max(48, int(2 * math.pi * max(rx, ry) / 2))
        for i in range(steps + 1):
            a = 2 * math.pi * i / steps
            self.circle(cx + rx * math.cos(a), cy + ry * math.sin(a),
                        width / 2, colour)

    def polygon(self, points, colour, alpha=1.0):
        pts = [(x * SS, y * SS) for x, y in points]
        ys = [p[1] for p in pts]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(pts)
        for yy in range(y0, y1 + 1):
            scan = yy + 0.5
            nodes = []
            for i in range(n):
                x_a, y_a = pts[i]
                x_b, y_b = pts[(i + 1) % n]
                if (y_a <= scan < y_b) or (y_b <= scan < y_a):
                    nodes.append(x_a + (scan - y_a) * (x_b - x_a) / (y_b - y_a))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                if alpha >= 1.0:
                    self._span(yy, round(nodes[i]), round(nodes[i + 1]), colour)
                else:
                    self._blend_span(yy, round(nodes[i]),
                                     round(nodes[i + 1]), colour, alpha)

    def line(self, x0, y0, x1, y1, width, colour, alpha=1.0):
        length = math.hypot(x1 - x0, y1 - y0)
        steps = max(2, int(length / max(1.0, width / 3)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                        width / 2, colour, alpha)

    def polyline(self, points, width, colour, alpha=1.0):
        for i in range(len(points) - 1):
            self.line(points[i][0], points[i][1],
                      points[i + 1][0], points[i + 1][1],
                      width, colour, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, width, colour, alpha=1.0):
        steps = max(12, int(abs(a1 - a0) * max(rx, ry) / 2))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            point = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev is not None:
                self.line(prev[0], prev[1], point[0], point[1],
                          width, colour, alpha)
            prev = point

    def rounded_rect(self, x, y, w, h, r, colour, alpha=1.0):
        self.rect(x + r, y, w - 2 * r, h, colour, alpha)
        self.rect(x, y + r, w, h - 2 * r, colour, alpha)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, colour, alpha)

    def outlined_ellipse(self, cx, cy, rx, ry, fill, outline=INK, ow=5):
        self.ellipse(cx, cy, rx + ow / 2, ry + ow / 2, outline)
        self.ellipse(cx, cy, rx - ow / 2, ry - ow / 2, fill)

    def outlined_polygon(self, points, fill, outline=INK, ow=5):
        self.polyline(points + [points[0]], ow, outline)
        self.polygon(points, fill)

    def downsample(self):
        """Box-average SSxSS blocks into the final 1024x1024 RGB bytes."""
        out = bytearray(OUT_W * OUT_H * 3)
        src = self.px
        for y in range(OUT_H):
            row0 = (y * SS) * W * 3
            row1 = (y * SS + 1) * W * 3
            dst = y * OUT_W * 3
            for x in range(OUT_W):
                o0 = row0 + x * SS * 3
                o1 = row1 + x * SS * 3
                d = dst + x * 3
                out[d] = (src[o0] + src[o0 + 3] + src[o1] + src[o1 + 3]) >> 2
                out[d + 1] = (src[o0 + 1] + src[o0 + 4] +
                              src[o1 + 1] + src[o1 + 4]) >> 2
                out[d + 2] = (src[o0 + 2] + src[o0 + 5] +
                              src[o1 + 2] + src[o1 + 5]) >> 2
        return bytes(out)


# ---- scene pieces --------------------------------------------------------

def draw_cafe(cv):
    """Morning cafe: arched window, menu board, shelf, string lights,
    wooden counter. Kept quiet so the owl and the mug own the frame."""
    cv.vgradient(0, 0, 1024, 1024, WALL_TOP, WALL_BOT)
    # wainscot band behind the counter
    cv.rect(0, 618, 1024, 150, WAINSCOT)
    for x in range(40, 1024, 92):
        cv.rect(x, 632, 6, 122, mix(WAINSCOT, WOOD_DARK, 0.35))
    cv.rect(0, 612, 1024, 10, WOOD_DARK)

    # arched window, top-left, early sun
    cv.rounded_rect(58, 58, 286, 392, 130, INK)
    cv.rounded_rect(68, 68, 266, 372, 122, SKY)
    cv.circle(150, 168, 52, SUN)
    cv.circle(150, 168, 66, SUN, alpha=0.35)
    cv.ellipse(252, 150, 62, 24, CREAM, alpha=0.9)
    cv.ellipse(120, 300, 86, 30, mix(SKY, CREAM, 0.55), alpha=0.85)
    cv.ellipse(268, 356, 78, 34, mix(SKY, CREAM, 0.4), alpha=0.8)
    cv.rect(192, 68, 10, 372, INK)
    cv.rect(68, 252, 266, 10, INK)
    # curtains, tied back
    cv.polygon([(68, 68), (150, 68), (118, 300), (82, 440), (68, 440)], CURTAIN)
    cv.polygon([(334, 68), (262, 68), (292, 300), (322, 440), (334, 440)], CURTAIN)
    cv.polygon([(68, 68), (150, 68), (140, 120), (68, 130)], mix(CURTAIN, INK, 0.18))
    cv.polygon([(334, 68), (262, 68), (272, 120), (334, 130)], mix(CURTAIN, INK, 0.18))
    # sunbeam slanting across the counter
    cv.polygon([(120, 450), (330, 450), (640, 790), (330, 790)], SUN, alpha=0.16)

    # menu board, top-right, chalk doodles only (no words to misread)
    cv.rounded_rect(700, 64, 272, 238, 16, WOOD_DARK)
    cv.rounded_rect(714, 78, 244, 210, 10, BOARD)
    cv.arc(792, 150, 34, 30, math.pi * 0.95, math.pi * 1.95, 6, CHALK)
    cv.arc(856, 150, 34, 30, math.pi * 1.05, math.pi * 2.05, 6, CHALK)
    cv.polyline([(760, 168), (824, 226), (890, 164)], 6, CHALK)
    cv.line(748, 252, 900, 252, 5, CHALK, alpha=0.75)
    cv.line(748, 272, 946, 272, 5, CHALK, alpha=0.55)

    # shelf with jars under the board
    cv.rect(676, 386, 320, 14, WOOD_DARK)
    cv.rect(676, 386, 320, 5, WOOD_LIGHT)
    for jx, jw, jh, jc in ((700, 44, 62, TEAL_BOOK), (758, 38, 50, GOLD),
                           (810, 48, 70, MUG), (874, 40, 54, APRON),
                           (928, 44, 64, C("#8a6fb8"))):
        cv.rounded_rect(jx, 386 - jh, jw, jh, 8, jc)
        cv.rect(jx + 4, 386 - jh - 8, jw - 8, 10, WOOD_DARK)
        cv.rect(jx + 8, 386 - jh + 12, 8, jh - 26, CREAM, alpha=0.45)

    # string lights across the top
    pts = []
    for i in range(41):
        x = 20 + i * 24.6
        y = 26 + 34 * math.sin(i / 40 * math.pi * 2.2) ** 2
        pts.append((x, y))
    cv.polyline(pts, 3, INK)
    for i in range(1, 40, 3):
        x, y = pts[i]
        cv.line(x, y, x, y + 14, 3, INK)
        cv.circle(x, y + 26, 15, SUN, alpha=0.35)
        cv.circle(x, y + 26, 9, C("#ffe9a8"))

    # counter: top surface, then the front face
    cv.polygon([(0, 768), (1024, 768), (1024, 824), (0, 824)], WOOD_LIGHT)
    cv.rect(0, 824, 1024, 200, WOOD)
    cv.rect(0, 818, 1024, 10, WOOD_DARK)
    for x in range(30, 1024, 128):
        cv.rect(x, 842, 7, 160, mix(WOOD, WOOD_DARK, 0.5))
    for i in range(9):  # grain streaks on the counter top
        y = 780 + i * 5
        cv.line(30 + (i * 97) % 300, y, 420 + (i * 131) % 520, y, 3,
                mix(WOOD_LIGHT, WOOD_DARK, 0.35), alpha=0.6)


def draw_books(cv):
    """The cookbook stack the tiny owl stands on to reach the mug."""
    cv.ellipse(382, 884, 196, 26, INK, alpha=0.18)          # soft shadow
    # bottom book, teal
    cv.rounded_rect(214, 836, 336, 48, 10, INK)
    cv.rounded_rect(220, 840, 324, 40, 8, TEAL_BOOK)
    cv.rect(238, 840, 16, 40, mix(TEAL_BOOK, INK, 0.3))
    cv.rect(430, 852, 92, 14, GOLD)
    # top book, red, slightly askew
    cv.polygon([(244, 792), (548, 780), (556, 826), (252, 840)], INK)
    cv.polygon([(252, 796), (540, 785), (547, 821), (259, 834)], RED_BOOK)
    cv.polygon([(252, 796), (540, 785), (542, 796), (254, 807)], CREAM)
    cv.line(300, 812, 420, 806, 7, GOLD)
    cv.circle(492, 808, 11, GOLD)


def feather_tuft(cv, x, y, angle, length, colour):
    """One ruffled feather: a tapered spike leaning at `angle`."""
    tip = (x + length * math.cos(angle), y + length * math.sin(angle))
    side = angle + math.pi / 2
    base_a = (x + 13 * math.cos(side), y + 13 * math.sin(side))
    base_b = (x - 13 * math.cos(side), y - 13 * math.sin(side))
    cv.polygon([base_a, tip, base_b], colour)


def draw_owl_body(cv):
    """Body, belly, apron, feet. Head and pouring wing come later so
    they can overlap the mug and pitcher correctly."""
    # tail feathers peeking behind, left
    for ang, ln in ((-2.75, 92), (-2.45, 104), (-2.15, 92)):
        feather_tuft(cv, 258, 700, ang + math.pi, ln, OWL_DEEP)
    # body
    cv.outlined_ellipse(404, 548, 196, 252, OWL, ow=7)
    # speckled feather scallops on the shoulders
    for row in range(3):
        for i in range(5):
            x = 292 + i * 56 + (row % 2) * 26
            y = 392 + row * 44
            if math.hypot((x - 404) / 180, (y - 548) / 236) < 0.92:
                cv.arc(x, y, 24, 18, math.pi * 0.15, math.pi * 0.85, 5,
                       OWL_DARK, alpha=0.55)
    # belly
    cv.ellipse(404, 616, 128, 168, BELLY)
    for row in range(4):
        for i in range(3):
            x = 356 + i * 48 + (row % 2) * 22
            y = 540 + row * 52
            cv.arc(x, y, 20, 14, math.pi * 0.15, math.pi * 0.85, 4,
                   mix(BELLY, OWL, 0.45), alpha=0.8)
    # left wing, clutching its own apron strap in concentration
    cv.polygon([(250, 470), (196, 610), (226, 724), (300, 700),
                (322, 560), (300, 478)], INK)
    cv.polygon([(254, 482), (208, 608), (234, 708), (292, 686),
                (310, 562), (292, 488)], OWL_DARK)
    for i in range(3):
        cv.line(248 + i * 6, 560 + i * 44, 282 + i * 4, 640 + i * 30, 5,
                OWL_DEEP, alpha=0.7)

    # apron: bib, skirt, straps, pocket, side bow
    cv.polygon([(322, 452), (486, 452), (528, 780), (280, 780)], INK)
    cv.polygon([(330, 460), (478, 460), (518, 772), (290, 772)], APRON)
    cv.polygon([(330, 460), (478, 460), (486, 540), (322, 540)], APRON_LIGHT)
    cv.line(330, 462, 372, 372, 17, APRON_DARK)     # neck straps
    cv.line(478, 462, 440, 372, 17, APRON_DARK)
    cv.line(306, 600, 502, 600, 9, APRON_DARK)      # waist tie line
    cv.polygon([(516, 600), (566, 572), (560, 626)], APRON_DARK)   # bow
    cv.polygon([(516, 600), (562, 640), (528, 652)], APRON_DARK)
    cv.circle(518, 602, 13, APRON_DARK)
    # pocket with a thermometer and a pencil poking out
    cv.rounded_rect(356, 648, 104, 92, 12, APRON_DARK)
    cv.rounded_rect(364, 656, 88, 76, 9, APRON_LIGHT)
    cv.line(392, 660, 384, 606, 11, STEEL_DARK)
    cv.circle(383, 600, 12, MUG)
    cv.line(430, 658, 442, 610, 11, GOLD)
    cv.polygon([(442, 610), (448, 592), (434, 598)], INK)
    # a crooked heart stitched on the bib, foreshadowing the latte
    heart(cv, 342, 572, 20, MUG, shear=0.35, droop=6)
    for fx in (322, 488):                                # apron folds
        cv.line(fx, 616, fx - 6, 750, 5, APRON_DARK, alpha=0.45)
    for hx in range(306, 500, 26):                       # hem stitching
        cv.line(hx, 756, hx + 13, 756, 4, CREAM, alpha=0.8)

    # feet gripping the top cookbook, toes curled with effort
    for fx in (330, 452):
        for toe in (-26, 0, 26):
            cv.line(fx, 782, fx + toe, 806, 17, BEAK)
            cv.circle(fx + toe, 806, 9, BEAK)
        cv.ellipse(fx, 778, 34, 18, BEAK)


def heart(cv, cx, cy, size, colour, shear=0.0, droop=0.0, outline=None,
          squash=1.0):
    """Parametric heart. `shear` leans it sideways and `droop` drags the
    tip down-left: together they make the foam heart hilariously crooked
    instead of clip-art perfect. Left lobe is drawn bigger than the right."""
    pts = []
    for i in range(97):
        t = 2 * math.pi * i / 96
        x = 16 * math.sin(t) ** 3
        y = (13 * math.cos(t) - 5 * math.cos(2 * t)
             - 2 * math.cos(3 * t) - math.cos(4 * t))
        if x < 0:
            x *= 1.14                      # the over-enthusiastic left lobe
            y *= 1.10
        else:
            x *= 0.88                      # the shy right lobe
        px = cx + x * size / 16 + shear * (-y) * size / 16
        py = cy - y * size / 16 * squash
        if y < -9:                         # near the tip: let it sag
            px -= droop * (-y - 9) / 8
            py += droop * 0.55 * squash * (-y - 9) / 8
        pts.append((px, py))
    if outline is not None:
        cv.polyline(pts + [pts[0]], 6, outline)
    cv.polygon(pts, colour)
    return pts


def draw_owl_head(cv):
    """The face sells it: one eye half-shut, the other wide and locked on
    the pour, ruffled tufts, foam on one cheek, a yawn held in."""
    # ear tufts, ruffled at odd angles (it slept on them)
    feather_tuft(cv, 296, 322, -2.25, 72, OWL_DEEP)
    feather_tuft(cv, 326, 296, -1.95, 62, OWL_DARK)
    feather_tuft(cv, 516, 314, -0.72, 78, OWL_DEEP)
    feather_tuft(cv, 490, 292, -1.05, 56, OWL_DARK)
    feather_tuft(cv, 404, 278, -1.35, 48, OWL_DARK)   # one cowlick
    # head
    cv.outlined_ellipse(404, 412, 172, 150, OWL, ow=7)
    # cream heart-shaped face mask, two lobes
    cv.ellipse(344, 414, 86, 104, CREAM)
    cv.ellipse(466, 414, 86, 104, CREAM)
    cv.polygon([(292, 452), (518, 452), (404, 566)], CREAM)
    cv.ellipse(404, 470, 96, 84, CREAM)
    # brow feathers: left drooping, right raised in effort
    cv.arc(338, 356, 52, 30, math.pi * 1.08, math.pi * 1.78, 13, OWL_DEEP)
    cv.arc(472, 340, 52, 30, math.pi * 1.22, math.pi * 1.92, 13, OWL_DEEP)

    # left eye: half-shut. Amber iris mostly hidden under a heavy lid,
    # one lash, a sleepy shine.
    cv.outlined_ellipse(340, 424, 46, 50, C("#fffdf6"), ow=6)
    cv.circle(348, 438, 27, C("#c97b2d"))
    cv.circle(352, 440, 14, INK)
    cv.circle(358, 430, 6, CREAM)
    cv.polygon([(296, 400), (322, 380), (360, 376), (386, 394),
                (388, 428), (362, 444), (326, 446), (300, 432)],
               OWL)                                     # the heavy lid
    cv.arc(340, 420, 44, 34, math.pi * 0.12, math.pi * 0.88, 6, INK)
    cv.arc(340, 424, 47, 51, math.pi * 1.02, math.pi * 1.98, 7, INK)
    cv.line(296, 430, 272, 444, 7, INK)                 # lash
    cv.line(300, 448, 280, 466, 6, INK)
    # right eye: wide open, pupil dragged down-right toward the heart
    cv.outlined_ellipse(472, 416, 48, 54, C("#fffdf6"), ow=6)
    cv.circle(488, 434, 29, C("#c97b2d"))
    cv.circle(494, 438, 15, INK)
    cv.circle(502, 426, 7, CREAM)
    cv.circle(484, 450, 4, CREAM)
    cv.line(516, 392, 540, 376, 7, INK)                 # startled lashes
    cv.line(522, 414, 548, 406, 6, INK)

    # cheeks, beak pinched in concentration, tongue tip of effort
    cv.ellipse(302, 492, 34, 20, CHEEK, alpha=0.75)
    cv.ellipse(512, 488, 34, 20, CHEEK, alpha=0.75)
    cv.polygon([(380, 478), (430, 478), (405, 514)], INK)
    cv.polygon([(386, 481), (424, 481), (405, 507)], BEAK)
    cv.ellipse(405, 514, 15, 10, C("#e88ca0"))          # tongue tip
    # foam splatter on the right cheek + one drip off a tuft
    cv.circle(528, 470, 15, FOAM)
    cv.circle(546, 484, 9, FOAM)
    cv.circle(514, 488, 8, FOAM)
    cv.circle(560, 252, 9, FOAM)
    cv.line(556, 262, 550, 292, 7, FOAM)
    cv.circle(549, 298, 7, FOAM)


def draw_mug_and_pour(cv):
    """Oversized coral mug in the foreground; the latte surface is a wide
    tilted ellipse so the crooked heart reads at a glance."""
    cv.ellipse(768, 892, 224, 30, INK, alpha=0.20)      # shadow
    cv.ellipse(768, 878, 238, 34, CREAM)                # saucer
    cv.ellipse(768, 872, 238, 34, mix(CREAM, INK, 0.12))
    cv.ellipse(768, 868, 190, 26, CREAM)
    # handle behind the body of the mug
    cv.ring(952, 742, 62, 84, 34, INK)
    cv.ring(952, 742, 62, 84, 24, MUG_DARK)
    # mug body: tapered, rounded bottom
    body = [(592, 636), (944, 636), (922, 838), (888, 872),
            (648, 872), (614, 838)]
    cv.outlined_polygon(body, MUG, ow=7)
    cv.polygon([(592, 636), (680, 636), (668, 872), (648, 872),
                (614, 838)], MUG_LIGHT)                 # lit side
    cv.polygon([(856, 636), (944, 636), (922, 838), (888, 872),
                (852, 872)], MUG_DARK)                  # shaded side
    # a sleepy crescent moon badge on the mug (the night owl's own mug)
    cv.circle(768, 756, 44, GOLD)
    cv.circle(790, 742, 38, MUG)
    cv.circle(724, 716, 7, GOLD)
    cv.circle(812, 792, 6, GOLD)
    # rim and latte surface
    cv.outlined_ellipse(768, 636, 178, 72, LATTE, ow=7)
    cv.ellipse(768, 636, 158, 60, LATTE_DARK)
    cv.ellipse(768, 634, 150, 56, LATTE)
    # crema swirls around the edge
    cv.arc(768, 636, 132, 48, math.pi * 0.08, math.pi * 0.72, 9,
           mix(LATTE, FOAM, 0.45))
    cv.arc(768, 636, 118, 42, math.pi * 1.15, math.pi * 1.8, 8,
           mix(LATTE, FOAM, 0.35))
    # THE crooked heart: big, sheared, tip drooping, foam-white with a
    # tan edge so it pops off the crema. Slight vertical squash because
    # we see the surface at an angle.
    heart(cv, 746, 626, 108, FOAM, shear=0.30, droop=30,
          outline=mix(LATTE_DARK, FOAM, 0.35), squash=0.62)
    # a wobbly foam trail from the heart toward the pour point, plus
    # splatter dots that escaped onto the rim
    cv.polyline([(806, 612), (828, 600), (844, 606)], 13, FOAM)
    for sx, sy, sr in ((636, 618, 8), (664, 606, 6), (884, 650, 7),
                       (612, 652, 6), (906, 622, 5)):
        cv.circle(sx, sy, sr, FOAM)
    # steam curls, drifting left toward the owl's sleepy eye
    for sx, phase in ((648, 0.0), (700, 1.4)):
        pts = []
        for i in range(25):
            t = i / 24
            pts.append((sx + 20 * math.sin(phase + t * 5.2) - 26 * t,
                        600 - 104 * t))
        cv.polyline(pts, 8, CREAM, alpha=0.30)
        cv.polyline(pts, 3, C("#ffffff"), alpha=0.38)


def draw_pitcher_and_wing(cv):
    """Right wing stretched out, trembling pitcher tipped over the mug,
    a thin wobbly stream of milk falling into the heart."""
    # wing reaching from the shoulder to the pitcher
    cv.polygon([(528, 486), (668, 402), (724, 430), (640, 540),
                (548, 572)], INK)
    cv.polygon([(534, 492), (664, 412), (712, 434), (636, 530),
                (554, 560)], OWL_DARK)
    for i in range(3):                                   # wing feather lines
        cv.line(566 + i * 34, 508 - i * 22, 640 + i * 26, 452 - i * 12, 5,
                OWL_DEEP, alpha=0.7)
    # pitcher, tipped toward the mug, spout at lower right
    jug = [(688, 330), (806, 306), (852, 352), (838, 452),
           (792, 492), (706, 484), (672, 420)]
    cv.outlined_polygon(jug, STEEL, ow=7)
    cv.polygon([(688, 330), (740, 320), (736, 486), (706, 484),
                (672, 420)], C("#e2ebee"))               # lit side
    cv.polygon([(806, 306), (852, 352), (838, 452), (792, 492),
                (780, 400)], STEEL_DARK)                 # shaded side
    cv.ellipse(752, 322, 62, 20, INK)                    # mouth
    cv.ellipse(752, 320, 54, 15, MILK)                   # milk inside
    cv.polygon([(838, 352), (884, 392), (846, 408)], STEEL_DARK)  # spout
    cv.ring(676, 404, 34, 52, 20, INK)                   # handle
    cv.ring(676, 404, 34, 52, 12, STEEL_DARK)
    # wing-tip feathers curled over the handle, white-knuckled
    for i in range(3):
        cv.ellipse(664, 378 + i * 30, 26, 15, OWL_DEEP)
        cv.ellipse(658, 374 + i * 30, 18, 10, OWL_DARK)
    # the stream: thin, wobbly, dotted where it breaks up
    stream = [(872, 398), (866, 452), (874, 506), (862, 556), (850, 600)]
    cv.polyline(stream, 10, MILK)
    cv.polyline(stream, 4, C("#ffffff"))
    for sx, sy, sr in ((888, 470, 6), (842, 524, 5), (884, 566, 5)):
        cv.circle(sx, sy, sr, MILK)
    # motion tremble marks by the pitcher
    for mx, my in ((648, 320), (628, 372), (884, 318)):
        cv.arc(mx, my, 20, 20, math.pi * 0.7, math.pi * 1.5, 6, INK,
               alpha=0.55)


def draw_sleepy_marks(cv):
    """Zzz drifting up from the half-shut eye, plus counter splatters and
    a tiny 'first!' badge pinned to the apron bib."""
    for zx, zy, zs, alpha in ((196, 330, 30, 0.95), (150, 268, 42, 0.8),
                              (96, 192, 56, 0.6)):
        wdt = max(6, zs // 5)
        cv.polyline([(zx, zy), (zx + zs, zy), (zx, zy + zs),
                     (zx + zs, zy + zs)], wdt, C("#7a5aa8"), alpha=alpha)
    # milk splatters on the counter between books and mug
    for sx, sy, sr in ((580, 846, 10), (612, 866, 7), (552, 868, 6),
                       (966, 856, 8), (120, 858, 9), (158, 876, 6)):
        cv.ellipse(sx, sy, sr * 1.7, sr * 0.62, MILK, alpha=0.9)
    # scattered coffee beans
    for bx, by, ang in ((556, 806, 0.6), (596, 822, -0.4), (140, 812, 1.1),
                        (980, 806, 0.2)):
        cv.ellipse(bx, by, 15, 10, C("#6b4226"))
        cv.line(bx - 10 * math.cos(ang), by - 10 * math.sin(ang),
                bx + 10 * math.cos(ang), by + 10 * math.sin(ang), 4,
                C("#4a2c18"))
    # '1st!' badge: gold rosette on the bib with ribbon tails
    cv.polygon([(466, 556), (492, 556), (486, 606), (472, 590),
                (460, 606)], MUG)
    cv.circle(478, 540, 30, GOLD)
    cv.circle(478, 540, 30, INK, alpha=0.0)
    cv.ring(478, 540, 29, 29, 5, mix(GOLD, INK, 0.35))
    # hand-drawn '1' and '!' as strokes, big enough to read
    cv.polyline([(464, 526), (476, 518), (476, 556)], 8, INK)
    cv.line(494, 520, 494, 542, 8, INK)
    cv.circle(494, 554, 5, INK)
    # foreground: a croissant on a plate, waiting for the first customer,
    # and a striped towel over the counter edge
    cv.ellipse(150, 934, 128, 30, INK, alpha=0.16)
    cv.ellipse(150, 924, 132, 32, CREAM)
    cv.ellipse(150, 920, 104, 24, mix(CREAM, INK, 0.10))
    for cx, cy, rx, ry, tone in ((88, 902, 42, 30, C("#c47f3a")),
                                 (138, 888, 52, 38, C("#d99a4e")),
                                 (196, 902, 42, 30, C("#c47f3a"))):
        cv.outlined_ellipse(cx, cy, rx, ry, tone, ow=5)
    cv.arc(138, 892, 30, 22, math.pi * 1.1, math.pi * 1.9, 6, C("#a96a2e"))
    cv.arc(92, 904, 22, 16, math.pi * 1.1, math.pi * 1.9, 5, C("#a96a2e"))
    cv.arc(194, 904, 22, 16, math.pi * 1.1, math.pi * 1.9, 5, C("#a96a2e"))
    # a tiny potted herb on the counter, far left, for cafe depth
    cv.polygon([(52, 742), (118, 742), (108, 800), (62, 800)], INK)
    cv.polygon([(58, 748), (112, 748), (104, 794), (66, 794)], CURTAIN)
    for ang, ln in ((-2.4, 54), (-1.9, 66), (-1.35, 60), (-0.8, 50)):
        feather_tuft(cv, 85, 744, ang, ln, APRON_DARK)


def add_grain(cv):
    """Deterministic paper grain + soft vignette so flat shapes feel like
    a printed storybook page instead of vector clip-art."""
    seed = 20261217
    for _ in range(5200):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        x = seed % 1024
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        y = seed % 1024
        tone = CREAM if (seed >> 9) % 2 else INK
        cv.rect(x, y, 2, 2, tone, alpha=0.05)
    for i in range(26):                                  # vignette steps
        a = 0.012
        cv.rect(0, i * 3, 1024, 3, INK, alpha=a)
        cv.rect(0, 1024 - (i + 1) * 3, 1024, 3, INK, alpha=a)
        cv.rect(i * 3, 0, 3, 1024, INK, alpha=a)
        cv.rect(1024 - (i + 1) * 3, 0, 3, 1024, INK, alpha=a)


def write_png(path, rgb):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = bytearray()
    stride = OUT_W * 3
    for y in range(OUT_H):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", OUT_W, OUT_H,
                                        8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)


def main():
    cv = Canvas()
    draw_cafe(cv)
    draw_books(cv)
    draw_owl_body(cv)
    draw_mug_and_pour(cv)
    draw_pitcher_and_wing(cv)
    draw_owl_head(cv)
    draw_sleepy_marks(cv)
    add_grain(cv)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, "entry.png"), cv.downsample())


if __name__ == "__main__":
    main()
