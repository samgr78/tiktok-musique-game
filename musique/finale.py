"""Fin de vidéo : plus d'anneaux, la musique continue sans interruption et un
visualiseur prend le relais (barres en couronne + onde dans le disque)."""
import math

import numpy as np
import pygame

from . import fx
from .track import SR
from .video import FPS

GROW_S = 0.6           # durée de la transition (cercle qui s'agrandit, décor qui s'efface)
RADIUS = 270.0         # rayon final du cercle
BANDS = 48


def spectrum(mono: np.ndarray, n_frames: int, start_frame: int, bands=BANDS) -> np.ndarray:
    """Niveau (0-1) de `bands` bandes de fréquences par image (à partir de start_frame)."""
    win = 2048
    edges = np.geomspace(50, 11000, bands + 1)
    freqs = np.fft.rfftfreq(win, 1 / SR)
    idx = []
    for i in range(bands):
        ix = np.where((freqs >= edges[i]) & (freqs < edges[i + 1]))[0]
        idx.append(ix if len(ix) else np.array([np.argmin(np.abs(freqs - edges[i]))]))
    hann = np.hanning(win)
    out = np.zeros((n_frames, bands), np.float32)
    for f in range(start_frame, n_frames):
        c = int(f / FPS * SR)
        seg = mono[max(0, c - win // 2): c + win // 2]
        if len(seg) < win:
            seg = np.pad(seg, (0, win - len(seg)))
        mag = np.abs(np.fft.rfft(seg * hann))
        out[f] = [20 * np.log10(mag[ix].mean() + 1e-6) for ix in idx]
    part = out[start_frame:] if n_frames > start_frame else out
    lo, hi = np.percentile(part, 20, axis=0), np.percentile(part, 99, axis=0)
    out = np.clip((out - lo) / (hi - lo + 1e-6), 0, 1)
    # lissage léger dans le temps (barres moins nerveuses)
    for f in range(start_frame + 1, n_frames):
        out[f] = np.maximum(out[f], out[f - 1] * 0.82)
    return out


def ease(since: float) -> float:
    k = min(1.0, max(0.0, since / GROW_S))
    return 1 - (1 - k) ** 3


def radius(since: float, r0: float) -> float:
    return r0 + (RADIUS - r0) * ease(since)


def draw(surf, glow, center, since, levels, mono, t, r0, top, bottom):
    """Barres symétriques autour du cercle (dégradé haut → bas) + onde à l'intérieur."""
    cx, cy = center
    k = ease(since)
    rv = radius(since, r0)
    n = len(levels)
    bars = 2 * n
    base = rv + 14
    for b in range(bars):
        i = b if b < n else bars - 1 - b               # miroir gauche / droite
        a = -math.pi / 2 + 2 * math.pi * (b + 0.5) / bars
        lvl = float(levels[i])
        length = (14 + 250 * lvl ** 1.25) * k
        color = fx.lerp(top, bottom, (1 - math.sin(-a)) / 2)
        p1 = (cx + math.cos(a) * base, cy + math.sin(a) * base)
        p2 = (cx + math.cos(a) * (base + length), cy + math.sin(a) * (base + length))
        pygame.draw.line(surf, color, p1, p2, 8)
        glow.line(p1, p2, fx.scale(color, 0.55), 18)
    # onde de la musique dans le disque
    c0 = int(t * SR)
    seg = mono[c0: c0 + 2048]
    if len(seg) == 2048:
        pts = []
        m = 120
        amp = 120 * k
        for i in range(m):
            v = float(seg[i * 2048 // m])
            ang = -math.pi / 2 + 2 * math.pi * i / m
            rr = rv * 0.72 + amp * v * 1.8
            pts.append((cx + math.cos(ang) * rr, cy + math.sin(ang) * rr))
        pygame.draw.aalines(surf, (225, 225, 235), True, pts)
