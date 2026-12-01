"""Ambiances de couleurs : deux teintes qui se mélangent dans le champ d'anneaux."""
import random
from dataclasses import dataclass

RGB = tuple[int, int, int]

# (couleur A, couleur B) du champ d'anneaux
THEMES = [
    ((236, 84, 128), (245, 178, 64)),     # rose / orange
    ((120, 90, 255), (60, 210, 255)),     # violet / cyan
    ((40, 230, 160), (220, 250, 90)),     # menthe / citron
    ((255, 70, 70), (255, 200, 80)),      # rouge / or
    ((70, 120, 255), (240, 90, 220)),     # bleu / magenta
    ((255, 120, 60), (255, 60, 140)),     # corail / framboise
]

BALL_COLORS = [(80, 255, 140), (255, 230, 60), (90, 160, 255), (255, 90, 200), (255, 140, 50), (180, 110, 255)]


@dataclass
class Palette:
    a: RGB
    b: RGB
    balls: list[RGB]
    inner: RGB = (14, 12, 20)


def random_palette(rng: random.Random, n_balls: int = 2) -> Palette:
    a, b = rng.choice(THEMES)
    if rng.random() < 0.5:
        a, b = b, a
    return Palette(a, b, rng.sample(BALL_COLORS, n_balls))
