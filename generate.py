#!/usr/bin/env python3
"""Astral Age Sprint — One Minute of Star Magic.

Generative video program: renders one vertical MP4 video (1080x1920,
60 seconds, H.264 + AAC) as the pilot for an 80s New Age space magic
fantasy series, plus the 8-still judging sheet (keyframes.jpg) made with
the exact ffmpeg commands the bounty rules publish.

Everything in the video is original and made by this program: procedural
nebula skies, chrome geometry, glowing sigils, crystals, a hooded
traveller character, and a synthesized ambient pad. No real people, no
borrowed clips, art, music, logos or characters from other properties.

Deterministic: fixed seed 1987 everywhere, no network, no wall clock.
Run:  python3 generate.py
Out:  video.mp4  keyframes.jpg  (plus stills/ intermediates, not committed)
"""

import json
import math
import os
import random
import subprocess
import sys

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

SEED = 1987
W, H = 1080, 1920
FPS = 30
DURATION = 60.0
SHOT_LEN = 7.5
N_SHOTS = 8
HERE = os.path.dirname(os.path.abspath(__file__))
STILLS_DIR = os.path.join(HERE, "stills")

# 80s New Age space magic palette: deep indigo night, neon pink/cyan,
# warm gold starlight, violet cloak, chrome silver.
INK = (8, 6, 28)          # near-black indigo
INDIGO = (24, 16, 64)
VIOLET = (88, 44, 160)
MAGENTA = (214, 64, 160)
PINK = (255, 110, 190)
CYAN = (80, 220, 255)
TEAL = (40, 180, 190)
GOLD = (255, 196, 90)
CREAM = (255, 240, 210)
CHROME_HI = (235, 240, 255)
CHROME_LO = (70, 80, 120)
CLOAK = (42, 26, 74)
CLOAK_EDGE = (120, 220, 255)


def rng():
    """One deterministic RNG for the whole render."""
    return random.Random(SEED)


def np_rng():
    return np.random.RandomState(SEED)


def vgrad(w, h, stops):
    """Vertical gradient. stops: [(pos0..1, (r,g,b)), ...]."""
    arr = np.zeros((h, w, 3), dtype=np.float32)
    ys = np.linspace(0.0, 1.0, h, dtype=np.float32)
    cols = np.zeros((h, 3), dtype=np.float32)
    for j in range(3):
        xp = [s[0] for s in stops]
        fp = [s[1][j] for s in stops]
        cols[:, j] = np.interp(ys, xp, fp)
    arr[:, :, :] = cols[:, None, :]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def add_blob(img, cx, cy, rx, ry, color, strength=1.0):
    """Add a soft elliptical nebula blob (Gaussian falloff)."""
    arr = np.asarray(img).astype(np.float32)
    yy, xx = np.mgrid[0:img.height, 0:img.width]
    dx = (xx - cx) / max(rx, 1.0)
    dy = (yy - cy) / max(ry, 1.0)
    fall = np.exp(-(dx * dx + dy * dy) * 2.0)
    for j in range(3):
        arr[:, :, j] += fall * color[j] * strength
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def screen(img, layer):
    """Screen-composite a glow layer over the base image."""
    return ImageChops.screen(img, layer)


def glow_copy(img, blur=24):
    """A blurred copy of an image, for halo compositing."""
    return img.filter(ImageFilter.GaussianBlur(blur))


def starfield(img, n=420, seed=SEED):
    """Crisp stars: fixed-seed points, varied size/brightness, a few flares."""
    r = random.Random(seed)
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(n):
        x = r.uniform(0, W)
        y = r.uniform(0, H * 0.82)
        b = r.uniform(0.35, 1.0)
        s = r.choice([1, 1, 1, 2, 2, 3])
        col = (255, 255, 255, int(255 * b))
        if r.random() < 0.12:
            col = (150, 220, 255, int(255 * b))
        elif r.random() < 0.08:
            col = (255, 210, 160, int(255 * b))
        d.ellipse([x - s / 2, y - s / 2, x + s / 2, y + s / 2], fill=col)
        if s >= 3 and r.random() < 0.5:
            ln = 9
            d.line([x - ln, y, x + ln, y], fill=(255, 255, 255, int(120 * b)), width=1)
            d.line([x, y - ln, x, y + ln], fill=(255, 255, 255, int(120 * b)), width=1)
    return img


def grad_poly(base, points, top_color, bottom_color):
    """Fill a polygon with a vertical gradient (light top, dark bottom)."""
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    x0, x1 = int(min(xs)), int(max(xs)) + 1
    y0, y1 = int(min(ys)), int(max(ys)) + 1
    grad = vgrad(x1 - x0, y1 - y0, [(0.0, top_color), (1.0, bottom_color)])
    mask = Image.new("L", (x1 - x0, y1 - y0), 0)
    md = ImageDraw.Draw(mask)
    md.polygon([(x - x0, y - y0) for x, y in points], fill=255)
    base.paste(grad, (x0, y0), mask)
    return base


def ridge(base, y_base, peaks, color):
    """A dark mountain/ridge silhouette across the frame."""
    d = ImageDraw.Draw(base)
    pts = [(0, H)] + peaks + [(W, H)]
    d.polygon(pts, fill=color)
    return base


def draw_sigil(d, cx, cy, r, color, width=4):
    """Concentric glowing rings with rune ticks: the series sigil."""
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=width)
    d.ellipse([cx - r * 0.72, cy - r * 0.72, cx + r * 0.72, cy + r * 0.72],
              outline=color, width=max(2, width - 1))
    d.ellipse([cx - r * 0.16, cy - r * 0.16, cx + r * 0.16, cy + r * 0.16],
              outline=color, width=width)
    ticks = 12
    for k in range(ticks):
        a = 2 * math.pi * k / ticks
        x1 = cx + math.cos(a) * r * 0.86
        y1 = cy + math.sin(a) * r * 0.86
        x2 = cx + math.cos(a) * r * 1.02
        y2 = cy + math.sin(a) * r * 1.02
        d.line([x1, y1, x2, y2], fill=color, width=3)
    d.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=color)
    return d


def draw_crystal(base, x, y, w, h, color, hi_color):
    """One faceted luminous crystal, base at (x, y), height h."""
    d = ImageDraw.Draw(base, "RGBA")
    tip = (x, y - h)
    left = (x - w / 2, y - h * 0.18)
    right = (x + w / 2, y - h * 0.18)
    bl = (x - w * 0.32, y)
    br = (x + w * 0.32, y)
    grad_poly(base, [tip, right, br, bl, left], hi_color, color)
    d = ImageDraw.Draw(base, "RGBA")
    d.polygon([tip, right, (x, y - h * 0.18)], fill=(255, 255, 255, 60))
    d.line([tip, left], fill=(255, 255, 255, 170), width=3)
    d.line([tip, right], fill=(255, 255, 255, 170), width=3)
    d.line([left, bl], fill=(255, 255, 255, 70), width=2)
    return base


def draw_traveller(base, fx, fy, s, staff=True, facing=1):
    """The hooded traveller: one consistent silhouette.

    (fx, fy) = feet position, s = figure height in px, facing = +1/-1.
    Deep violet cloak, cyan trim, glowing eyes + amulet, chrome staff
    with a glowing orb. Drawn as a dark silhouette against bright sky.
    """
    d = ImageDraw.Draw(base, "RGBA")
    # cloak: tapered, slightly flared hem
    hip = fy - s * 0.52
    shoulder = fy - s * 0.86
    hem_w = s * 0.30
    sh_w = s * 0.13
    pts = [
        (fx - sh_w, shoulder),
        (fx + sh_w, shoulder),
        (fx + hem_w, fy),
        (fx + hem_w * 0.92, fy - s * 0.06),
        (fx - hem_w * 0.92, fy - s * 0.06),
        (fx - hem_w, fy),
    ]
    d.polygon(pts, fill=CLOAK + (255,))
    # cloak fold lines
    d.line([fx - sh_w * 0.4, shoulder + 6, fx - hem_w * 0.55, fy - 8],
           fill=(20, 12, 44, 255), width=max(2, int(s * 0.012)))
    d.line([fx + sh_w * 0.4, shoulder + 6, fx + hem_w * 0.55, fy - 8],
           fill=(20, 12, 44, 255), width=max(2, int(s * 0.012)))
    # cyan hem trim
    d.line([fx - hem_w * 0.94, fy - s * 0.05, fx + hem_w * 0.94, fy - s * 0.05],
           fill=CLOAK_EDGE + (255,), width=max(2, int(s * 0.014)))
    # hood: pointed, over the shoulders (a hood, not a helmet)
    hy = shoulder - s * 0.055
    apex = (fx, hy - s * 0.115)
    hood = [(fx - s * 0.105, hy + s * 0.075), (fx - s * 0.085, hy - s * 0.02),
            apex, (fx + s * 0.085, hy - s * 0.02), (fx + s * 0.105, hy + s * 0.075)]
    d.polygon(hood, fill=CLOAK + (255,))
    # face opening: near-black, with two glowing eyes
    d.ellipse([fx - s * 0.055, hy - s * 0.045, fx + s * 0.055, hy + s * 0.045],
              fill=(4, 2, 12, 255))
    ex = s * 0.024
    ey = hy - s * 0.008
    er = max(1.5, s * 0.007)
    d.ellipse([fx - ex - er, ey - er, fx - ex + er, ey + er], fill=CYAN + (255,))
    d.ellipse([fx + ex - er, ey - er, fx + ex + er, ey + er], fill=CYAN + (255,))
    # glowing amulet at the chest
    ay = shoulder + s * 0.10
    d.ellipse([fx - s * 0.016, ay - s * 0.016, fx + s * 0.016, ay + s * 0.016],
              fill=CYAN + (255,))
    # chrome staff with glowing orb, held to the figure's side
    if staff:
        sx = fx + facing * s * 0.24
        d.line([sx, fy - s * 1.02, sx, fy], fill=(200, 205, 225, 255),
               width=max(2, int(s * 0.012)))
        oy = fy - s * 1.06
        d.ellipse([sx - s * 0.035, oy - s * 0.035, sx + s * 0.035, oy + s * 0.035],
                  fill=GOLD + (255,))
    return base


def add_traveller_glow(img, fx, fy, s):
    """Soft halo around the traveller's eyes, amulet and staff orb."""
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(layer)
    hy = fy - s * 0.86 - s * 0.055
    d.ellipse([fx - s * 0.06, hy - s * 0.06, fx + s * 0.06, hy + s * 0.06],
              fill=(14, 64, 74))
    ay = fy - s * 0.86 + s * 0.10
    d.ellipse([fx - s * 0.06, ay - s * 0.06, fx + s * 0.06, ay + s * 0.06],
              fill=(30, 140, 160))
    oy = fy - s * 1.06
    sx = fx + s * 0.24
    d.ellipse([sx - s * 0.09, oy - s * 0.09, sx + s * 0.09, oy + s * 0.09],
              fill=(120, 80, 20))
    halo = glow_copy(layer, blur=26)
    return screen(img, halo)


def vignette(img, strength=0.26):
    """Airbrush finish: darken the corners, keep the centre bright."""
    arr = np.asarray(img).astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    dx = (xx - W / 2) / (W / 2)
    dy = (yy - H / 2) / (H / 2)
    dist = np.sqrt(dx * dx + dy * dy)
    mask = 1.0 - strength * np.clip(dist - 0.55, 0, 1) ** 2
    arr *= mask[:, :, None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def grain(img, amount=3.0):
    """A whisper of fixed-seed film grain (kills banding, keeps JPEG small)."""
    r = np_rng()
    noise = r.normal(0.0, amount, (H, W, 1)).astype(np.float32)
    arr = np.asarray(img).astype(np.float32) + noise
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def finish(img):
    """Shared finish for every still: vignette + grain."""
    return grain(vignette(img))


def shot_1_ridge():
    """Shot 1 (0-7.5s) THE OPENING: traveller on a chrome ridge under a
    vast nebula sky, sigil ring on the horizon. No fade, no title: the
    character and the mood are in the first frame."""
    img = vgrad(W, H, [(0.0, INK), (0.45, INDIGO), (0.72, VIOLET), (1.0, (64, 20, 74))])
    img = add_blob(img, 820, 300, 560, 330, (120, 40, 110), 0.85)
    img = add_blob(img, 240, 620, 480, 300, (30, 90, 130), 0.8)
    img = add_blob(img, 540, 1150, 700, 260, (150, 60, 90), 0.55)
    img = starfield(img, 420)
    # sigil ring glowing on the horizon
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    draw_sigil(ImageDraw.Draw(layer), 540, 1180, 150, (255, 200, 110), width=5)
    img = screen(img, glow_copy(layer, blur=22))
    d = ImageDraw.Draw(img)
    draw_sigil(d, 540, 1180, 150, (255, 210, 130), width=4)
    # ridges: far (violet haze) then near (near-black)
    ridge(img, 1500, [(0, 1420), (180, 1330), (420, 1410), (700, 1300),
                      (900, 1400), (1080, 1350)], (38, 22, 72))
    ridge(img, 1560, [(0, 1560), (260, 1480), (540, 1550), (820, 1470),
                      (1080, 1540)], (14, 9, 34))
    # small glowing crystals on the near ridge (the lower third is not empty)
    for (x, y, w, h, col, hi) in [
            (180, 1620, 60, 170, (40, 120, 150), (120, 230, 255)),
            (880, 1640, 70, 200, (150, 50, 130), (255, 140, 210)),
            (700, 1680, 46, 130, (120, 60, 150), (230, 150, 255))]:
        draw_crystal(img, x, y, w, h, col, hi)
    draw_traveller(img, 430, 1540, 360, staff=True, facing=1)
    img = add_traveller_glow(img, 430, 1540, 360)
    return finish(img)


def shot_2_sigil_gate():
    """Shot 2 (7.5-15s): the traveller before a giant glowing sigil
    suspended between two chrome obelisks, staff raised."""
    img = vgrad(W, H, [(0.0, INK), (0.5, (20, 14, 58)), (1.0, (52, 22, 88))])
    img = add_blob(img, 540, 420, 620, 380, (40, 100, 140), 0.8)
    img = add_blob(img, 180, 900, 420, 300, (130, 50, 110), 0.6)
    img = starfield(img, 380)
    # chrome obelisks framing the sigil
    grad_poly(img, [(150, 1560), (210, 1560), (195, 620), (165, 620)],
              CHROME_HI, CHROME_LO)
    grad_poly(img, [(870, 1560), (930, 1560), (915, 620), (885, 620)],
              CHROME_HI, CHROME_LO)
    d = ImageDraw.Draw(img)
    d.line([165, 620, 195, 620], fill=(255, 255, 255, 255), width=4)
    d.line([885, 620, 915, 620], fill=(255, 255, 255, 255), width=4)
    # giant sigil with halo
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    draw_sigil(ImageDraw.Draw(layer), 540, 820, 300, (255, 190, 90), width=7)
    img = screen(img, glow_copy(layer, blur=30))
    d = ImageDraw.Draw(img)
    draw_sigil(d, 540, 820, 300, (255, 205, 120), width=6)
    # floor: dark with a reflective sheen under the sigil
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 1560, W, H], fill=(10, 7, 26, 255))
    d.ellipse([340, 1580, 740, 1660], fill=(255, 190, 90, 46))
    draw_traveller(img, 540, 1560, 260, staff=True, facing=1)
    img = add_traveller_glow(img, 540, 1560, 260)
    return finish(img)


def shot_3_crystal_field():
    """Shot 3 (15-22.5s): the traveller walks a path through a field of
    luminous crystals under twin moons."""
    img = vgrad(W, H, [(0.0, (10, 8, 36)), (0.55, (36, 22, 84)), (1.0, (70, 26, 96))])
    img = add_blob(img, 800, 350, 500, 300, (110, 50, 120), 0.7)
    img = add_blob(img, 260, 700, 420, 260, (30, 110, 120), 0.6)
    img = starfield(img, 400)
    # twin moons with halos
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    dl = ImageDraw.Draw(layer)
    dl.ellipse([760, 180, 860, 280], fill=(200, 210, 220))
    dl.ellipse([880, 300, 930, 350], fill=(160, 190, 210))
    img = screen(img, glow_copy(layer, blur=26))
    d = ImageDraw.Draw(img)
    d.ellipse([760, 180, 860, 280], fill=(240, 244, 255))
    d.ellipse([880, 300, 930, 350], fill=(220, 232, 245))
    # crystal field: far row small, near row tall
    ridge(img, 1560, [(0, 1560), (300, 1500), (700, 1560), (1080, 1500)],
          (16, 10, 40))
    for (x, y, w, h, col, hi) in [
            (180, 1500, 90, 320, (150, 50, 130), (255, 140, 210)),
            (330, 1520, 70, 240, (40, 120, 150), (120, 230, 255)),
            (760, 1500, 100, 360, (120, 60, 150), (230, 150, 255)),
            (930, 1530, 80, 280, (150, 50, 130), (255, 140, 210)),
            (120, 1620, 130, 420, (50, 130, 150), (140, 235, 255)),
            (980, 1640, 120, 400, (130, 60, 150), (235, 150, 255))]:
        draw_crystal(img, x, y, w, h, col, hi)
    draw_traveller(img, 540, 1560, 300, staff=True, facing=1)
    img = add_traveller_glow(img, 540, 1560, 300)
    return finish(img)


def shot_4_nebula_sea():
    """Shot 4 (22.5-30s): the traveller in a chrome skiff on a mirror
    sea of liquid nebula, stars above and below."""
    img = vgrad(W, H, [(0.0, INK), (0.5, (28, 18, 70)), (0.62, (90, 40, 120)),
                       (1.0, (16, 10, 44))])
    img = add_blob(img, 300, 300, 560, 320, (120, 50, 110), 0.85)
    img = add_blob(img, 820, 480, 480, 300, (30, 110, 130), 0.8)
    img = starfield(img, 420)
    # sea: mirrored nebula below the horizon
    img = add_blob(img, 700, 1450, 640, 300, (60, 40, 120), 0.7)
    img = add_blob(img, 260, 1650, 520, 280, (20, 100, 120), 0.65)
    d = ImageDraw.Draw(img, "RGBA")
    d.line([0, 1180, W, 1180], fill=(255, 200, 160, 110), width=3)
    # reflected stars in the sea
    r = random.Random(SEED + 4)
    for _ in range(130):
        x = r.uniform(0, W)
        y = r.uniform(1220, 1880)
        b = r.uniform(0.25, 0.8)
        d.ellipse([x - 1, y - 1, x + 1, y + 1], fill=(255, 255, 255, int(255 * b)))
    # chrome skiff: sleek hull + soft reflection
    grad_poly(img, [(430, 1290), (650, 1290), (610, 1340), (470, 1340)],
              CHROME_HI, CHROME_LO)
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([440, 1340, 640, 1380], fill=(150, 170, 220, 60))
    draw_traveller(img, 540, 1290, 240, staff=True, facing=1)
    img = add_traveller_glow(img, 540, 1290, 240)
    return finish(img)


def shot_5_chrome_spire():
    """Shot 5 (30-37.5s): the traveller climbs a chrome spire that
    narrows toward a bright apex star; a smaller second spire and a
    glowing stair give the frame depth, and the traveller reads big."""
    img = vgrad(W, H, [(0.0, INK), (0.55, (22, 16, 60)), (1.0, (58, 24, 92))])
    img = add_blob(img, 540, 300, 600, 360, (130, 55, 115), 0.75)
    img = add_blob(img, 200, 800, 420, 300, (30, 100, 130), 0.6)
    img = add_blob(img, 860, 500, 380, 260, (120, 60, 110), 0.55)
    img = starfield(img, 400)
    # second, smaller spire behind on the left (depth)
    grad_poly(img, [(200, 1560), (330, 1560), (265, 820)], (150, 160, 200), (40, 46, 84))
    d = ImageDraw.Draw(img, "RGBA")
    d.line([265, 820, 200, 1560], fill=(255, 255, 255, 130), width=3)
    d.line([265, 820, 330, 1560], fill=(255, 255, 255, 130), width=3)
    # light beams from the main apex
    d.polygon([(540, 320), (430, 1560), (500, 1560)], fill=(255, 220, 150, 26))
    d.polygon([(540, 320), (580, 1560), (650, 1560)], fill=(160, 220, 255, 22))
    # the main spire: chrome tetrahedron, narrower so sky frames it
    grad_poly(img, [(540, 320), (300, 1560), (780, 1560)], CHROME_HI, (46, 54, 96))
    d = ImageDraw.Draw(img, "RGBA")
    d.line([540, 320, 300, 1560], fill=(255, 255, 255, 200), width=4)
    d.line([540, 320, 780, 1560], fill=(255, 255, 255, 200), width=4)
    d.line([300, 1560, 780, 1560], fill=(255, 255, 255, 120), width=3)
    # glowing centre seam + rune bands across the spire face
    d.line([540, 340, 540, 1560], fill=(160, 225, 255, 150), width=3)
    for y in (620, 900, 1180, 1420):
        w = (y - 320) / (1560 - 320) * 240
        d.line([540 - w, y, 540 + w, y], fill=(140, 220, 255, 130), width=3)
    # glowing spiral stair: steps centred on the seam, shrinking with
    # the spire so every step stays on the face
    for k in range(16):
        t = k / 15.0
        sy = 1560 - t * 1080
        w = (sy - 320) / (1560 - 320) * 240
        ln = max(14, w * 0.55)
        d.line([540 - ln, sy, 540 + ln, sy], fill=(120, 230, 255, 235), width=6)
    # apex star with halo
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    dl = ImageDraw.Draw(layer)
    dl.ellipse([500, 280, 580, 360], fill=(200, 170, 90))
    img = screen(img, glow_copy(layer, blur=26))
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([528, 308, 552, 332], fill=(255, 250, 230, 255))
    # the traveller, big and central on the stair
    draw_traveller(img, 540, 1260, 300, staff=True, facing=1)
    img = add_traveller_glow(img, 540, 1260, 300)
    return finish(img)


def shot_6_star_forge():
    """Shot 6 (37.5-45s) CLOSE-UP: the traveller holds a newborn star
    above the staff; warm gold light on the violet cloak."""
    img = vgrad(W, H, [(0.0, (12, 8, 34)), (0.55, (44, 22, 82)), (1.0, (20, 10, 40))])
    img = add_blob(img, 540, 900, 700, 420, (60, 40, 110), 0.7)
    img = starfield(img, 260)
    # warm gold wash behind the figure (the star's light)
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    dl = ImageDraw.Draw(layer)
    dl.ellipse([340, 480, 740, 880], fill=(150, 95, 25))
    img = screen(img, glow_copy(layer, blur=60))
    # crystal anvil at the bottom, narrower, with small crystals at its base
    grad_poly(img, [(430, 1920), (650, 1920), (610, 1620), (470, 1620)],
              (90, 100, 150), (30, 34, 70))
    d = ImageDraw.Draw(img, "RGBA")
    d.line([470, 1620, 610, 1620], fill=(255, 230, 170, 160), width=4)
    draw_crystal(img, 350, 1900, 70, 220, (40, 120, 150), (120, 230, 255))
    draw_crystal(img, 730, 1900, 60, 180, (150, 50, 130), (255, 140, 210))
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([380, 1840, 700, 1920], fill=(255, 200, 110, 40))
    # the traveller, large, from behind, staff raised to the star
    draw_traveller(img, 540, 1520, 560, staff=True, facing=1)
    # the newborn star: bright orb + rays + big halo, above the staff tip
    sx, sy = 540 + 560 * 0.24, 1520 - 560 * 1.06
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    dl = ImageDraw.Draw(layer)
    dl.ellipse([sx - 90, sy - 90, sx + 90, sy + 90], fill=(255, 200, 110))
    img = screen(img, glow_copy(layer, blur=42))
    d = ImageDraw.Draw(img, "RGBA")
    for ang in range(0, 360, 30):
        a = math.radians(ang)
        x1 = sx + math.cos(a) * 52
        y1 = sy + math.sin(a) * 52
        x2 = sx + math.cos(a) * 120
        y2 = sy + math.sin(a) * 120
        d.line([x1, y1, x2, y2], fill=(255, 230, 170, 200), width=4)
    d.ellipse([sx - 46, sy - 46, sx + 46, sy + 46], fill=(255, 246, 220, 255))
    img = add_traveller_glow(img, 540, 1520, 560)
    return finish(img)


def shot_7_portal():
    """Shot 7 (45-52.5s): a spiral portal tears open the sky; the
    traveller steps toward it, cloak lit from within."""
    img = vgrad(W, H, [(0.0, INK), (0.5, (26, 16, 66)), (1.0, (60, 22, 90))])
    img = add_blob(img, 250, 320, 500, 300, (110, 50, 120), 0.7)
    img = add_blob(img, 850, 800, 440, 300, (30, 100, 130), 0.6)
    img = starfield(img, 400)
    # spiral portal: Archimedean swirl + bright core
    cx, cy = 540, 780
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    dl = ImageDraw.Draw(layer)
    pts = []
    for k in range(220):
        t = k / 219.0
        a = t * 4.6 * math.pi
        rr = 40 + t * 330
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a) * 0.82))
    dl.line(pts, fill=(150, 90, 220), width=10)
    dl.ellipse([cx - 70, cy - 70, cx + 70, cy + 70], fill=(190, 230, 255))
    img = screen(img, glow_copy(layer, blur=28))
    d = ImageDraw.Draw(img)
    d.line(pts, fill=(200, 170, 255), width=4)
    d.ellipse([cx - 58, cy - 58, cx + 58, cy + 58], fill=(235, 248, 255))
    # ground ridge + traveller stepping toward the light
    ridge(img, 1560, [(0, 1560), (300, 1490), (700, 1560), (1080, 1500)],
          (14, 9, 34))
    draw_traveller(img, 540, 1560, 320, staff=True, facing=1)
    img = add_traveller_glow(img, 540, 1560, 320)
    return finish(img)


def shot_8_return():
    """Shot 8 (52.5-60s) THE RETURN: same ridge as shot 1, the traveller
    holds the star aloft, and a new constellation in the shape of the
    sigil shines in the sky. The traveller is remembered by the last."""
    img = vgrad(W, H, [(0.0, INK), (0.45, INDIGO), (0.72, VIOLET), (1.0, (74, 26, 82))])
    img = add_blob(img, 820, 300, 560, 330, (140, 55, 120), 0.95)
    img = add_blob(img, 240, 620, 480, 300, (40, 110, 140), 0.9)
    img = add_blob(img, 540, 1150, 700, 260, (170, 80, 100), 0.65)
    img = starfield(img, 460)
    # the new constellation: sigil-shaped, bright connected stars
    cx, cy, r = 540, 520, 210
    pts = []
    for k in range(12):
        a = 2 * math.pi * k / 12
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pts.append((cx, cy))
    d = ImageDraw.Draw(img, "RGBA")
    for (x1, y1) in pts:
        for (x2, y2) in pts:
            if math.hypot(x1 - x2, y1 - y2) < r * 1.05 and (x1, y1) != (x2, y2):
                d.line([x1, y1, x2, y2], fill=(255, 240, 200, 70), width=2)
    for (x, y) in pts:
        d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=(255, 246, 220, 255))
        d.line([x - 12, y, x + 12, y], fill=(255, 246, 220, 160), width=2)
        d.line([x, y - 12, x, y + 12], fill=(255, 246, 220, 160), width=2)
    # horizon sigil, brighter than shot 1 (the journey changed the sky)
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    draw_sigil(ImageDraw.Draw(layer), 540, 1180, 150, (255, 205, 120), width=5)
    img = screen(img, glow_copy(layer, blur=22))
    d = ImageDraw.Draw(img)
    draw_sigil(d, 540, 1180, 150, (255, 215, 140), width=4)
    ridge(img, 1500, [(0, 1420), (180, 1330), (420, 1410), (700, 1300),
                      (900, 1400), (1080, 1350)], (38, 22, 72))
    ridge(img, 1560, [(0, 1560), (260, 1480), (540, 1550), (820, 1470),
                      (1080, 1540)], (14, 9, 34))
    draw_traveller(img, 430, 1560, 330, staff=True, facing=1)
    img = add_traveller_glow(img, 430, 1560, 330)
    # the star held aloft: bright orb + rays above the staff tip
    sx, sy = 430 + 330 * 0.24, 1560 - 330 * 1.06
    layer = Image.new("RGB", (W, H), (0, 0, 0))
    dl = ImageDraw.Draw(layer)
    dl.ellipse([sx - 46, sy - 46, sx + 46, sy + 46], fill=(255, 200, 110))
    img = screen(img, glow_copy(layer, blur=30))
    d = ImageDraw.Draw(img, "RGBA")
    for ang in range(0, 360, 45):
        a = math.radians(ang)
        d.line([sx + math.cos(a) * 26, sy + math.sin(a) * 26,
                sx + math.cos(a) * 62, sy + math.sin(a) * 62],
               fill=(255, 230, 170, 210), width=3)
    d.ellipse([sx - 22, sy - 22, sx + 22, sy + 22], fill=(255, 246, 220, 255))
    return finish(img)


SHOTS = [shot_1_ridge, shot_2_sigil_gate, shot_3_crystal_field,
         shot_4_nebula_sea, shot_5_chrome_spire, shot_6_star_forge,
         shot_7_portal, shot_8_return]


def render_stills(reuse=False):
    """Render the 8 shot stills (1080x1920 PNG) into stills/."""
    os.makedirs(STILLS_DIR, exist_ok=True)
    paths = []
    for i, fn in enumerate(SHOTS):
        p = os.path.join(STILLS_DIR, "shot-%d.png" % i)
        paths.append(p)
        if reuse and os.path.exists(p):
            print("reuse stills/shot-%d.png" % i)
            continue
        print("rendering shot %d/8: %s ..." % (i + 1, fn.__name__))
        img = fn()
        img.save(p)
        print("  wrote %s (%d bytes)" % (p, os.path.getsize(p)))
    return paths


def run(cmd, cwd=None):
    """Run a command, echo it, fail loudly on error."""
    print("+ " + " ".join(str(c) for c in cmd))
    subprocess.run(cmd, cwd=cwd, check=True)


def build_video(still_paths):
    """Assemble the 60s vertical video: slow Ken Burns zoom per shot,
    hard cuts, synthesized ambient pad. Deterministic (threads=1)."""
    seg_dir = os.path.join(STILLS_DIR, "segments")
    os.makedirs(seg_dir, exist_ok=True)
    segs = []
    for i, p in enumerate(still_paths):
        seg = os.path.join(seg_dir, "seg-%d.mp4" % i)
        segs.append(seg)
        if i % 2 == 0:
            zoom = "1+0.0004*on"        # slow push-in
        else:
            zoom = "1.09-0.0004*on"     # slow pull-out, never below 1.0
        run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", p,
             "-vf", "zoompan=z='%s':d=225:s=1080x1920:fps=30" % zoom,
             "-t", "7.5", "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-threads", "1", seg])
    # concat the 8 shots (hard cuts, 8 x 7.5s = 60.0s)
    lst = os.path.join(seg_dir, "list.txt")
    with open(lst, "w") as f:
        for s in segs:
            f.write("file '%s'\n" % s)
    novid = os.path.join(STILLS_DIR, "novid.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
         "-i", lst, "-c", "copy", novid])
    # original ambient pad: layered detuned sines + soft noise wash,
    # slow tremolo, 60s, fully synthesized (no borrowed music)
    pad = ("0.16*sin(2*PI*55*t)*(0.8+0.2*sin(2*PI*0.07*t))"
           "+0.13*sin(2*PI*110*t)*(0.8+0.2*sin(2*PI*0.11*t))"
           "+0.10*sin(2*PI*164.81*t)+0.09*sin(2*PI*220*t)"
           "+0.06*sin(2*PI*277.18*t)+0.05*sin(2*PI*329.63*t)")
    audio = os.path.join(STILLS_DIR, "pad.m4a")
    run(["ffmpeg", "-v", "error", "-y",
         "-f", "lavfi", "-i", "aevalsrc=%s:s=48000:d=60" % pad,
         "-f", "lavfi", "-i", "anoisesrc=d=60:c=white:a=0.012",
         "-filter_complex",
         "[1:a]lowpass=f=900[noise];[0:a][noise]amix=inputs=2:normalize=0,"
         "afade=t=in:st=0:d=0.8,afade=t=out:st=59.2:d=0.8,volume=0.9[a]",
         "-map", "[a]", "-c:a", "aac", "-b:a", "128k", audio])
    out = os.path.join(HERE, "video.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-i", novid, "-i", audio,
         "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "copy",
         "-movflags", "+faststart", "-shortest", out])
    print("wrote %s (%d bytes)" % (out, os.path.getsize(out)))
    return out


# The sheet commands, verbatim from the bounty rules: 8 stills at
# T=(i+0.5)*D/8, each fitted in 248x441 on black, tiled 4x2.
KEYFRAMES_SH = r"""set -e
D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 video.mp4)
for i in 0 1 2 3 4 5 6 7; do
  T=$(awk -v i=$i -v d="$D" 'BEGIN { printf "%.3f", (i + 0.5) * d / 8 }')
  ffmpeg -v error -y -ss "$T" -i video.mp4 -frames:v 1 \
    -vf "scale=248:441:force_original_aspect_ratio=decrease,pad=248:441:(ow-iw)/2:(oh-ih)/2:black" still-$i.png
done
ffmpeg -v error -y -i still-%d.png -vf "tile=4x2:padding=4:color=black" -frames:v 1 -q:v 3 keyframes.jpg
"""


def build_keyframes():
    """Make keyframes.jpg with the rules' exact commands. If it is over
    the 1 MiB gate, re-run the tile step at -q:v 8 (as the rules say)."""
    print("+ <rules keyframes commands>")
    subprocess.run(["bash", "-c", KEYFRAMES_SH], cwd=HERE, check=True)
    kf = os.path.join(HERE, "keyframes.jpg")
    size = os.path.getsize(kf)
    print("keyframes.jpg: %d bytes" % size)
    if size > 1048576:
        print("over the 1 MiB gate: re-tiling at -q:v 8")
        run(["ffmpeg", "-v", "error", "-y", "-i", "still-%d.png",
             "-vf", "tile=4x2:padding=4:color=black", "-frames:v", "1",
             "-q:v", "8", "keyframes.jpg"], cwd=HERE)
        print("keyframes.jpg now: %d bytes" % os.path.getsize(kf))
    for i in range(8):
        os.remove(os.path.join(HERE, "still-%d.png" % i))
    return kf


def probe(path):
    """ffprobe summary: duration, resolution, codecs, streams."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration,size",
                        "-show_entries", "stream=codec_type,codec_name,width,height",
                        "-of", "json", path],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--reuse-stills", action="store_true",
                    help="skip re-rendering stills that already exist")
    ap.add_argument("--keep-stills", action="store_true",
                    help="keep the stills/ intermediates after the run")
    args = ap.parse_args()
    stills = render_stills(reuse=args.reuse_stills)
    video = build_video(stills)
    kf = build_keyframes()
    info = probe(video)
    fmt = info.get("format", {})
    print("VIDEO %s" % video)
    print("  duration: %s s  size: %s bytes" % (fmt.get("duration"), fmt.get("size")))
    for st in info.get("streams", []):
        print("  stream: %s" % json.dumps(st))
    kim = Image.open(kf)
    print("KEYFRAMES %s: %dx%d, %d bytes" % (kf, kim.width, kim.height,
                                            os.path.getsize(kf)))
    assert kim.width <= 1024 and kim.height <= 1024, "sheet over 1024px"
    assert os.path.getsize(kf) <= 1048576, "sheet over 1 MiB"
    assert os.path.getsize(video) <= 100 * 1024 * 1024, "video over 100 MiB"
    print("OK: video.mp4 + keyframes.jpg ready")
    print(video)
    if not args.keep_stills:
        import shutil
        shutil.rmtree(STILLS_DIR, ignore_errors=True)
        print("cleaned stills/ intermediates")


if __name__ == "__main__":
    main()
