"""Ambiances de couleurs : fond sombre + dégradé arc-en-ciel néon pour les anneaux."""
import colorsys
import random
from dataclasses import dataclass

RGB = tuple[int, int, int]

THEMES = [
    ((6, 6, 18), (22, 10, 44), (130, 100, 255)),
    ((4, 12, 26), (6, 34, 60), (0, 200, 255)),
    ((14, 4, 18), (48, 8, 40), (255, 70, 180)),
    ((4, 18, 18), (6, 46, 42), (0, 255, 190)),
    ((8, 8, 10), (26, 26, 34), (230, 230, 255)),
]


@dataclass
class Palette:
    bg_top: RGB
    bg_bottom: RGB
    neon: RGB
    hue_start: float          # teinte du premier anneau
    hue_span: float           # étendue du dégradé (1.0 = arc-en-ciel complet)
    ball: RGB = (255, 255, 255)

    def ring(self, k: int, n: int) -> RGB:
        h = (self.hue_start + self.hue_span * k / max(1, n - 1)) % 1.0
        r, g, b = colorsys.hls_to_rgb(h, 0.58, 1.0)
        return int(r * 255), int(g * 255), int(b * 255)


def random_palette(rng: random.Random) -> Palette:
    top, bottom, neon = rng.choice(THEMES)
    return Palette(top, bottom, neon, rng.random(), rng.choice([0.35, 0.6, 1.0]))
