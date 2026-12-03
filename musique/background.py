"""Décor spatial généré (aucune image externe) : ciel, nébuleuse, étoiles, lune, planète."""
import random
from dataclasses import dataclass

import numpy as np
from PIL import Image

from .video import HEIGHT, WIDTH


@dataclass
class Theme:
    name: str
    sky_top: tuple
    sky_mid: tuple
    sky_bottom: tuple
    nebula: tuple          # teinte de la nébuleuse
    nebula2: tuple
    moon: tuple
    planet: tuple
    rim: tuple             # atmosphère de la planète
    lights: tuple          # lumières des villes
    glow: tuple            # halo autour du cercle quand la musique joue
    ball: tuple
    inner: tuple           # teinte du disque central
    bars: tuple = ((255, 240, 120), (110, 240, 255))   # visualiseur de fin : haut → bas


THEMES = [
    Theme("nuit violette", (12, 14, 46), (78, 58, 132), (28, 36, 92), (170, 110, 200), (240, 150, 120),
          (226, 218, 170), (16, 26, 66), (110, 170, 255), (255, 210, 120), (255, 196, 130),
          (255, 226, 60), (70, 46, 110), ((255, 240, 120), (110, 240, 255))),
    Theme("aube rose", (30, 14, 50), (150, 70, 120), (60, 30, 80), (255, 120, 160), (255, 180, 110),
          (250, 230, 200), (40, 20, 60), (255, 150, 200), (255, 220, 160), (255, 170, 150),
          (120, 240, 255), (90, 40, 90), ((255, 200, 235), (150, 120, 255))),
    Theme("aurore", (6, 18, 34), (20, 80, 100), (10, 30, 60), (60, 220, 170), (120, 160, 255),
          (210, 230, 220), (10, 30, 50), (90, 255, 200), (200, 255, 180), (150, 255, 210),
          (255, 120, 200), (20, 70, 80), ((190, 255, 140), (80, 200, 255))),
    Theme("planète rouge", (24, 8, 20), (120, 50, 60), (50, 20, 30), (255, 110, 80), (200, 90, 200),
          (240, 220, 190), (70, 24, 20), (255, 140, 90), (255, 200, 120), (255, 180, 110),
          (255, 255, 200), (90, 30, 40), ((255, 225, 110), (255, 90, 130))),
]


def _noise(rng: np.random.Generator, cells_x, cells_y):
    small = rng.random((cells_y, cells_x)).astype(np.float32)
    img = Image.fromarray((small * 255).astype(np.uint8)).resize((WIDTH, HEIGHT), Image.BICUBIC)
    return np.asarray(img, np.float32) / 255


def _fbm(rng, base=4, octaves=4):
    out = np.zeros((HEIGHT, WIDTH), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        c = base * 2 ** o
        out += amp * _noise(rng, c, int(c * HEIGHT / WIDTH) + 1)
        tot += amp
        amp *= 0.5
    return out / tot


def make_background(seed: int, theme: Theme):
    """Renvoie (décor, étoiles seules, disque intérieur), en float32 HxWx3."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    k = y / HEIGHT
    top, mid, bot = (np.array(c, np.float32) for c in (theme.sky_top, theme.sky_mid, theme.sky_bottom))
    w1 = np.clip(1 - np.abs(k - 0.45) / 0.45, 0, 1)[..., None]
    sky = top * (1 - k[..., None]) + bot * k[..., None]
    sky = sky * (1 - w1) + mid * w1

    # nébuleuse : deux couches de bruit colorées, plus fortes près du centre
    n1, n2 = _fbm(rng), _fbm(rng, 3)
    center = np.exp(-((x - WIDTH / 2) ** 2 + (y - HEIGHT * 0.42) ** 2) / (2 * 520 ** 2))
    sky += (np.clip(n1 - 0.45, 0, 1) * 1.6 * (0.4 + center))[..., None] * np.array(theme.nebula, np.float32) * 0.55
    sky += (np.clip(n2 - 0.5, 0, 1) * 1.6 * (0.3 + center))[..., None] * np.array(theme.nebula2, np.float32) * 0.45

    # étoiles (couche séparée : elles restent visibles dans les trous noirs des anneaux)
    stars = np.zeros((HEIGHT, WIDTH, 3), np.float32)
    n = 900
    sx, sy = rng.integers(0, WIDTH, n), rng.integers(0, HEIGHT, n)
    sb = rng.random(n) ** 3 * 200 + 40
    for xx, yy, b in zip(sx, sy, sb):
        stars[yy, xx] += b
        if b > 180:
            for d in (1, 2, 3):
                f = b * (0.55 / d)
                for ax, ay in ((d, 0), (-d, 0), (0, d), (0, -d)):
                    if 0 <= xx + ax < WIDTH and 0 <= yy + ay < HEIGHT:
                        stars[yy + ay, xx + ax] += f
    sky += stars * 0.8

    # lune (en haut à droite) avec cratères et halo
    mx, my, mr = WIDTH * 0.76 + rng.uniform(-40, 40), HEIGHT * 0.17 + rng.uniform(-30, 30), 112
    dm = np.hypot(x - mx, y - my)
    crater = _fbm(rng, 10, 3)
    moon = np.array(theme.moon, np.float32) * (0.72 + 0.4 * crater)[..., None]
    shade = np.clip((x - mx + y - my) / (mr * 3) + 0.85, 0.55, 1.05)[..., None]
    mask = np.clip(mr - dm + 0.5, 0, 1)[..., None]
    halo = (np.exp(-np.maximum(dm - mr, 0) / 70) * 0.35)[..., None] * np.array(theme.moon, np.float32)
    sky = sky * (1 - mask) + moon * shade * mask + halo * (1 - mask)

    # planète en bas : surface sombre, lumières, atmosphère lumineuse
    pr = 1500.0
    px, py = WIDTH / 2 + rng.uniform(-120, 120), HEIGHT * 0.78 + pr
    dp = np.hypot(x - px, y - py) - pr
    inside = np.clip(-dp + 0.5, 0, 1)[..., None]
    surf = np.array(theme.planet, np.float32) * (0.7 + 0.6 * _fbm(rng, 6, 3))[..., None]
    lights = np.clip(_fbm(rng, 60, 2) - 0.66, 0, 1) * 6 * np.clip(_fbm(rng, 5, 2) - 0.45, 0, 1) * 4
    surf += np.clip(lights, 0, 1)[..., None] * np.array(theme.lights, np.float32) * 0.22
    rim_in = np.exp(-np.maximum(-dp, 0) / 16)[..., None]
    rim_out = np.exp(-np.maximum(dp, 0) / 34)[..., None]
    rim = np.array(theme.rim, np.float32)
    sky = sky * (1 - inside) + surf * inside
    sky += rim * rim_in * inside * 0.9 + rim * rim_out * (1 - inside) * 0.8

    sky = np.clip(sky, 0, 255)
    # disque central : décor assombri et teinté
    inner = sky * 0.45 + np.array(theme.inner, np.float32) * 0.55
    return sky.astype(np.float32), np.clip(stars, 0, 255).astype(np.float32), inner.astype(np.float32)


def random_theme(rng: random.Random) -> Theme:
    return rng.choice(THEMES)
