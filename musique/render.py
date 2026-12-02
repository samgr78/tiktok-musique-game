"""Assemble une vidéo scriptée : décor spatial, anneaux fins, balle, compteur,
musique étouffée / normale selon les timecodes du morceau.

Les anneaux, le décor et le halo sont calculés pixel par pixel (numpy) ; la
balle, sa traînée et le compteur sont dessinés par-dessus (pygame).
"""
import random
from pathlib import Path

import numpy as np
import pygame

from . import fx, rings as R
from .background import make_background, random_theme
from .track import SR, clip_script, load, mix, muffle_filters, mux, script_envelope, write_wav
from .video import FPS, HEIGHT, WIDTH, VideoWriter, draw_text

CX, CY = WIDTH // 2, int(HEIGHT * 0.42)
WHITE = (255, 255, 255)
TRAIL_S = 0.14


def prepare(song, demo=None):
    """Charge l'extrait (normal + étouffé) et les passages normaux en temps de l'extrait."""
    if demo is not None:
        samples, segments = demo
        tmp = Path("/tmp/_demo_song.wav") if Path("/tmp").exists() else Path("_demo_song.wav")
        write_wav(samples, str(tmp))
        return samples, load(tmp, muffle_filters()), segments, len(samples) / SR
    normal = load(song.path)
    muffled = load(song.path, muffle_filters())
    start, end, segments = clip_script(song, len(normal) / SR)
    a, b = int(start * SR), int(end * SR)
    return normal[a:b], muffled[a:b], segments, (b - a) / SR


class Scene:
    """Calcule l'image de fond + anneaux + halo pour un instant donné."""

    def __init__(self, game: R.Game, theme, seed: int):
        self.bg, self.stars, self.inner_bg = make_background(seed, theme)
        y, x = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
        x -= CX
        y -= CY
        self.r = np.hypot(x, y)
        self.th = np.arctan2(y, x)
        self.u = (self.r - R.R0) / R.SPACING
        self.inner = (self.r < R.R0)[..., None]
        self.outside = self.r >= R.R0 - 1
        d = np.maximum(self.r - R.R0, 0)
        self.glow_shape = ((np.exp(-d / 120) * 0.6 + np.exp(-d / 380) * 0.18) * (self.r >= R.R0 - 30)).astype(np.float32)
        self.near = np.exp(-d / 260).astype(np.float32)
        self.wall = np.clip(2.2 - np.abs(self.r - R.R0), 0, 1).astype(np.float32)
        self.phi = np.array(game.phi, np.float32)
        self.gap = np.array(game.gap, np.float32)
        self.n = game.total
        self.glow_col = np.array(theme.glow, np.float32)
        self.gold = np.array((255, 205, 120), np.float32)
        self.white = np.array((235, 232, 255), np.float32)

    def _closed(self, g, half, r):
        d = np.abs((self.th - g + np.pi) % (2 * np.pi) - np.pi)
        return np.clip((d - half) * r / 1.5 + 0.5, 0, 1)

    def render(self, t: float, a: int, frac: float, glow: float) -> np.ndarray:
        img = np.where(self.inner, self.inner_bg, self.bg)
        if a < self.n:
            v = self.u + a + frac
            m = np.rint(v)
            dist = np.abs(v - m) * R.SPACING
            mi = m.astype(np.int32)
            valid = self.outside & (mi >= a) & (mi < self.n)
            mc = np.clip(mi, 0, self.n - 1)
            closed = self._closed(self.phi[mc] + R.OMEGA * t, self.gap[mc] / 2, np.maximum(self.r, R.R0))
            hole = (1 - closed) * valid
            line = np.clip(1.35 - dist, 0, 1) * closed * valid
            # trous : noir étoilé
            img = img * (1 - hole[..., None]) + self.stars * hole[..., None]
            # lignes blanches, dorées près du centre quand la musique joue
            warm = (glow * self.near)[..., None]
            col = self.white * (1 - warm) + self.gold * warm
            img += line[..., None] * col * (0.5 + 0.35 * glow)
            # paroi (anneau actif) dorée avec son ouverture
            wall = self.wall * self._closed(self.phi[a] + R.OMEGA * t, self.gap[a] / 2, R.R0)
        else:
            wall = self.wall
        img += wall[..., None] * self.gold * 0.9
        img += (self.glow_shape * glow)[..., None] * self.glow_col
        return np.clip(img, 0, 255).astype(np.uint8)


def make_video(song, out_path: Path, rng: random.Random, demo=None, log=print) -> dict:
    normal, muffled, segments, length = prepare(song, demo)
    game = R.build_game(segments, length, random.Random(rng.random()))
    late = [next(e for e in game.escapes if e >= a - 0.1) - a for a, _ in segments
            if any(e >= a - 0.1 for e in game.escapes)]
    log(f"  {len(segments)} passages normaux, {game.total} anneaux, "
        f"décalage max balle/musique {max(map(abs, late), default=0):.2f} s")

    env = script_envelope(len(normal), segments)
    audio = mix(normal, muffled, env)

    n_frames = int(length * FPS)
    mono = normal.mean(axis=1)
    hop = SR // FPS
    rms = np.array([np.sqrt(np.mean(mono[f * hop:(f + 1) * hop] ** 2) + 1e-9) for f in range(n_frames)])
    rms = np.clip(rms / (np.percentile(rms, 97) + 1e-6), 0, 1)
    # halo : suit l'état de la musique (montée rapide, descente douce) et pulse avec elle
    target = np.array([env[min(len(env) - 1, f * hop)] for f in range(n_frames)])
    glow = np.zeros(n_frames)
    for f in range(1, n_frames):
        k = 0.35 if target[f] > glow[f - 1] else 0.08
        glow[f] = glow[f - 1] + (target[f] - glow[f - 1]) * k
    glow = glow * (0.75 + 0.35 * rms)

    theme = random_theme(rng)
    scene = Scene(game, theme, rng.randrange(10 ** 6))
    gl = fx.GlowLayer()
    silent = out_path.with_suffix(".silent.mp4")
    writer = VideoWriter(str(silent))
    try:
        for f in range(n_frames):
            t = f / FPS
            a = game.broken_at(t)
            frac = 0.0
            if 0 < a < game.total and any(s <= t < e for s, e in game.carving):
                frac = min(1.0, (t - game.escapes[a - 1]) * R.RATE)
            arr = scene.render(t, a, frac, float(glow[f]))
            surf = pygame.image.frombuffer(arr.tobytes(), (WIDTH, HEIGHT), "RGB").copy()
            gl.clear()
            _ball(surf, gl, game, t, theme.ball)
            gl.apply(surf)
            left = max(0, game.total - a)
            draw_text(surf, str(left), 104, WHITE, (CX, CY), outline=(20, 12, 40), outline_px=2)
            writer.write(surf)
    finally:
        writer.close()

    wav = out_path.with_suffix(".wav")
    write_wav(audio[: int(length * SR)], str(wav))
    mux(str(silent), str(wav), str(out_path))
    silent.unlink()
    wav.unlink()
    return {"rings": game.total, "length": round(length, 2), "segments": [list(s) for s in segments],
            "theme": theme.name}


def _ball(surf, gl, game, t, color):
    pts = []
    steps = 10
    for i in range(steps, -1, -1):
        x, y = game.ball_at(max(0.0, t - TRAIL_S * i / steps))
        pts.append((CX + x, CY + y))
    # traînée effilée bleutée
    for i in range(1, len(pts)):
        k = i / len(pts)
        w = max(1, int(R.BALL_R * 1.3 * k))
        c = fx.lerp((90, 160, 255), (230, 245, 255), k)
        pygame.draw.line(surf, fx.scale(c, 0.35 + 0.6 * k), pts[i - 1], pts[i], w)
    x, y = pts[-1]
    gl.circle((x, y), R.BALL_R * 2.6, color)
    pygame.draw.circle(surf, color, (int(x), int(y)), int(R.BALL_R))
    pygame.draw.circle(surf, (255, 255, 235), (int(x), int(y)), int(R.BALL_R * 0.55))
