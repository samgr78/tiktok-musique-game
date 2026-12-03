"""Assemble une vidéo scriptée : décor spatial, anneaux fins, balle, compteur,
musique étouffée / normale selon les timecodes du morceau.

Les anneaux, le décor et le halo sont calculés pixel par pixel (numpy) ; la
balle, sa traînée et le compteur sont dessinés par-dessus (pygame).
"""
import random
from pathlib import Path

import numpy as np
import pygame

from . import finale, fx, rings as R
from .background import make_background, random_theme
from .track import SR, clip_script, load, mix, muffle_filters, mux, script_envelope, write_wav
from .video import FPS, HEIGHT, WIDTH, VideoWriter, draw_text

CX, CY = WIDTH // 2, int(HEIGHT * 0.42)
WHITE = (255, 255, 255)
TRAIL_S = 0.14


def prepare(song, demo=None):
    """Charge l'extrait (normal + étouffé) et les passages normaux en temps de l'extrait."""
    if demo is not None:
        samples, segments, drop = demo
        tmp = Path("/tmp/_demo_song.wav") if Path("/tmp").exists() else Path("_demo_song.wav")
        write_wav(samples, str(tmp))
        return samples, load(tmp, muffle_filters()), segments, drop, len(samples) / SR
    normal = load(song.path)
    muffled = load(song.path, muffle_filters())
    start, end, segments, drop = clip_script(song, len(normal) / SR)
    a, b = int(start * SR), int(end * SR)
    return normal[a:b], muffled[a:b], segments, drop, (b - a) / SR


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
        self.disc_col = np.array((12, 12, 18), np.float32)

    def _closed(self, g, half, r):
        d = np.abs((self.th - g + np.pi) % (2 * np.pi) - np.pi)
        return np.clip((d - half) * r / 1.5 + 0.5, 0, 1)

    def render_final(self, since: float, base: np.ndarray | None) -> np.ndarray:
        """Fin : fond noir étoilé, disque sombre, cercle blanc qui s'agrandit."""
        rv = finale.radius(since, R.R0)
        img = self.stars * 0.9
        disc = (self.r < rv)[..., None]
        img = np.where(disc, self.stars * 0.6 + self.disc_col, img)
        img = img + (np.clip(4.5 - np.abs(self.r - rv), 0, 1) * 255)[..., None]
        halo = np.exp(-np.maximum(rv - self.r, 0) / 18) * (self.r < rv) * 0.18
        img = img + (halo * 255)[..., None]
        k = finale.ease(since)
        if base is not None and k < 1:
            img = base.astype(np.float32) * (1 - k) + img * k
        flash = max(0.0, 1 - since / 0.45) * 150
        return np.clip(img + flash, 0, 255).astype(np.uint8)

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
    normal, muffled, segments, drop, length = prepare(song, demo)
    game = R.build_game(segments, length, random.Random(rng.random()), drop)
    late = [next(e for e in game.escapes if e >= a - 0.1) - a for a, _ in segments
            if any(e >= a - 0.1 for e in game.escapes)]
    log(f"  {len(segments)} passages normaux, {game.total} anneaux"
        + (f", drop à {drop:.1f} s de l'extrait" if drop is not None else "") + ", "
        f"décalage max balle/musique {max(map(abs, late), default=0):.2f} s")

    # après le dernier anneau, la musique continue normalement jusqu'à la fin
    if drop is not None:
        t_final = drop
        env_segs = segments + [(drop, length + 1)]
    else:
        t_final = game.carving[-1][1] if game.carving else length
        env_segs = segments[:-1] + [(segments[-1][0], length + 1)]
    env = script_envelope(len(normal), env_segs)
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

    final_f = int(t_final * FPS)
    levels = finale.spectrum(mono, n_frames, min(final_f, n_frames))
    if length - t_final > 0.5:
        log(f"  visualiseur de fin : {length - t_final:.1f} s")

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
            rate = next((r for s, e, r in game.carving if s <= t < e), None)
            if 0 < a < game.total and rate:
                frac = min(1.0, (t - game.escapes[a - 1]) * rate)
            since = t - t_final
            if since >= 0:
                base = scene.render(t, a, 0.0, float(glow[f])) if since < finale.GROW_S else None
                arr = scene.render_final(since, base)
            else:
                arr = scene.render(t, a, frac, float(glow[f]))
            surf = pygame.image.frombuffer(arr.tobytes(), (WIDTH, HEIGHT), "RGB").copy()
            gl.clear()
            if since < 0.15:
                _ball(surf, gl, game, t, theme.ball)
            if since >= 0:
                finale.draw(surf, gl, (CX, CY), since, levels[f], mono, t, R.R0, *theme.bars)
            gl.apply(surf)
            if since < 0.6:
                alpha = 1.0 if since < 0 else 1 - since / 0.6
                left = max(0, game.total - a)
                draw_text(surf, str(left), 104, fx.scale(WHITE, alpha), (CX, CY),
                          outline=(20, 12, 40), outline_px=2)
            writer.write(surf)
    finally:
        writer.close()

    wav = out_path.with_suffix(".wav")
    write_wav(audio[: int(length * SR)], str(wav))
    mux(str(silent), str(wav), str(out_path))
    silent.unlink()
    wav.unlink()
    return {"rings": game.total, "length": round(length, 2), "segments": [list(s) for s in segments],
            "drop": drop,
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
