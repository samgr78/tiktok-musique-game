"""Assemble une vidéo : champ d'anneaux + balles (physique) + musique étouffée/libérée.

Le champ d'anneaux est calculé pixel par pixel avec numpy (lignes très fines et
nettes) ; balles, étincelles, compteur et visualiseur sont dessinés par-dessus.
"""
import bisect
import math
import random
from pathlib import Path

import numpy as np
import pygame

from . import fx, rings as R
from .palette import random_palette
from .track import (OPEN_HOLD_S, SR, choose_clip, detect_drop, load, mix, muffle_filters, mux,
                    open_envelope, write_wav)
from .video import FPS, HEIGHT, WIDTH, VideoWriter, draw_text

CX, CY = WIDTH // 2, HEIGHT // 2
WHITE = (255, 255, 255)
TRAIL = 9                 # images de traînée derrière chaque balle
SPARK_LIFE = 0.7


def prepare(song, demo_samples=None, drop=None):
    """Charge la musique (normale + étouffée), trouve le drop et l'extrait à utiliser."""
    if demo_samples is not None:
        normal = demo_samples
        tmp = Path("/tmp/_demo_song.wav") if Path("/tmp").exists() else Path("_demo_song.wav")
        write_wav(normal, str(tmp))
        muffled = load(tmp, muffle_filters())
    else:
        normal = load(song.path)
        muffled = load(song.path, muffle_filters())
    duration = len(normal) / SR
    drop = drop if drop is not None else (song.drop if song and song.drop else detect_drop(normal))
    start, end = choose_clip(duration, drop, song.start if song else None)
    a, b = int(start * SR), int(end * SR)
    return normal[a:b], muffled[a:b], drop - start, end - start


# ---------------------------------------------------------------- champ d'anneaux (numpy)
class Field:
    def __init__(self, game: R.Game, pal):
        y, x = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
        x -= CX
        y -= CY
        self.r = np.hypot(x, y)
        self.th = np.arctan2(y, x)
        self.u = (self.r - R.R0) / R.SPACING
        self.j = np.rint(self.u)
        dist = np.abs(self.u - self.j) * R.SPACING
        self.line = np.clip(1.5 - dist, 0, 1) * 0.6 + 0.4 * np.clip(2.0 - dist, 0, 1)
        self.line *= (self.j >= 1)
        self.white = np.clip(5.5 - np.abs(self.r - R.R0), 0, 1)
        self.halo = np.exp(-np.maximum(np.abs(self.r - R.R0) - 5, 0) / 9).astype(np.float32) * 0.35
        self.inner = (self.r < R.R0 - 4)
        self.phi = np.array(game.phi[: game.total + 1], dtype=np.float32)
        self.gap = np.array(game.gap[: game.total + 1], dtype=np.float32)
        self.n = game.total
        self.ca = np.array(pal.a, np.float32)
        self.cb = np.array(pal.b, np.float32)
        self.cin = np.array(pal.inner, np.float32)
        self.ju = self.j.astype(np.int32)

    def _open(self, g, half, r):
        d = np.abs((self.th - g + np.pi) % (2 * np.pi) - np.pi)
        return np.clip((d - half) * r / 1.3 + 0.5, 0, 1)

    def render(self, t: float, a: int, level: float, after_drop: float | None) -> np.ndarray:
        img = np.zeros((HEIGHT, WIDTH, 3), np.float32)
        if a < self.n:
            m = a + self.ju
            valid = (self.ju >= 1) & (m < self.n)
            mc = np.clip(m, 0, self.n)
            closed = self._open(self.phi[mc] + R.OMEGA * t, self.gap[mc] / 2, self.r)
            k = self.line * closed * valid * (1.0 + 0.25 * level)
            s = 0.5 + 0.5 * np.sin(mc * 0.018 - t * 0.7 + 1.3 * np.sin(self.th + t * 0.25))
            for c in range(3):
                img[..., c] = (self.ca[c] + (self.cb[c] - self.ca[c]) * s) * k
            # paroi blanche = anneau actif
            wall = self._open(self.phi[a] + R.OMEGA * t, self.gap[a] / 2, R.R0)
            w = self.white * wall
            h = self.halo * wall
        else:
            w = self.white
            h = self.halo * (1 + 2 * max(0.0, 1 - (after_drop or 0) / 0.6))
        img[self.inner] = self.cin
        img += (w * 255)[..., None]
        img += (h * 170)[..., None]
        return np.clip(img, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- audio
def _tick(freq, dur=0.07):
    t = np.arange(int(dur * SR)) / SR
    return np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.018)


def _spectrum(mono: np.ndarray, n_frames: int, bands=48):
    """Niveau (0-1) de `bands` bandes de fréquence par image, pour le visualiseur."""
    win = 2048
    edges = np.geomspace(50, 11000, bands + 1)
    freqs = np.fft.rfftfreq(win, 1 / SR)
    idx = [np.where((freqs >= edges[i]) & (freqs < edges[i + 1]))[0] for i in range(bands)]
    idx = [ix if len(ix) else np.array([np.argmin(np.abs(freqs - edges[i]))]) for i, ix in enumerate(idx)]
    hann = np.hanning(win)
    out = np.zeros((n_frames, bands), np.float32)
    for f in range(n_frames):
        c = int(f / FPS * SR)
        seg = mono[max(0, c - win // 2): c + win // 2]
        if len(seg) < win:
            seg = np.pad(seg, (0, win - len(seg)))
        mag = np.abs(np.fft.rfft(seg * hann))
        out[f] = [20 * np.log10(mag[ix].mean() + 1e-6) for ix in idx]
    lo, hi = np.percentile(out, 20, axis=0), np.percentile(out, 99, axis=0)
    return np.clip((out - lo) / (hi - lo + 1e-6), 0, 1)


# ---------------------------------------------------------------- vidéo
def make_video(song, out_path: Path, rng: random.Random, demo_samples=None, drop=None,
               log=print) -> dict:
    normal, muffled, drop_v, length = prepare(song, demo_samples, drop)
    if drop_v < 15:
        raise ValueError(f"drop trop tôt dans l'extrait ({drop_v:.1f} s) : indique un autre 'start'")

    # 1) partie : vraie physique, on garde la plus rythmée parmi plusieurs essais
    game, info = R.best_game(drop_v, random.Random(rng.random()), OPEN_HOLD_S)
    log(f"  drop à {drop_v:.1f} s de l'extrait, {game.total} anneaux, son ouvert "
        f"{info['open'] * 100:.0f} % du temps avant le drop")
    esc_t = [e[0] for e in game.escapes]

    # 2) son : étouffé, libéré quelques secondes à chaque anneau cassé, normal après le drop
    env = open_envelope(len(normal), esc_t, drop_v)
    sfx = np.zeros(len(normal))
    last = -1.0
    for k, t in enumerate(esc_t):
        if t - last < 0.09:
            continue
        last = t
        s = _tick(1500 + 9 * (k % 60)) * 0.05
        i = int(t * SR)
        seg = s[: max(0, len(sfx) - i)]
        sfx[i:i + len(seg)] += seg
    audio = mix(normal, muffled, env, np.stack([sfx, sfx], axis=1))

    n_frames = int(length * FPS)
    mono = normal.mean(axis=1)
    rms = np.array([np.sqrt(np.mean(mono[int(f / FPS * SR): int(f / FPS * SR) + SR // FPS] ** 2) + 1e-9)
                    for f in range(n_frames)])
    rms = np.clip(rms / (np.percentile(rms, 98) + 1e-6), 0, 1)
    env_f = env[np.minimum(np.arange(n_frames) * (SR // FPS), len(env) - 1)]
    drop_f = int(drop_v * FPS)
    spec = _spectrum(mono, n_frames)

    # 3) images
    pal = random_palette(rng, R.N_BALLS)
    field = Field(game, pal)
    srng = random.Random(rng.random())
    stars = [(math.sqrt(srng.random()) * (R.R0 - 10), srng.uniform(0, 2 * math.pi),
              srng.uniform(1, 4), srng.uniform(0, 6.3)) for _ in range(420)]
    space = [(srng.uniform(-CX, CX), srng.uniform(-CY, CY), srng.uniform(0.3, 1)) for _ in range(220)]
    sparks = [[(srng.uniform(-1, 1), srng.uniform(-1, 1), srng.uniform(140, 420)) for _ in range(3)]
              for _ in range(max(1, game.total))]
    glow = fx.GlowLayer()
    silent = out_path.with_suffix(".silent.mp4")
    writer = VideoWriter(str(silent))
    try:
        for f in range(n_frames):
            t = f / FPS
            fi = min(f, len(game.frames) - 1)
            a = game.active[fi] if f < len(game.active) else game.total
            after = t - drop_v if f >= drop_f else None
            level = float(rms[f] * env_f[f])
            arr = field.render(t, a, level, after)
            surf = pygame.image.frombuffer(arr.tobytes(), (WIDTH, HEIGHT), "RGB").copy()
            glow.clear()

            # étoiles dans le disque
            for rr, ang, sp, ph in stars:
                b = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * sp + ph))
                ang2 = ang + t * 0.05
                c = int(200 * b)
                surf.set_at((int(CX + rr * math.cos(ang2)), int(CY + rr * math.sin(ang2))), (c, c, c))
            if after is not None:
                _space(surf, space, after)

            # étincelles des anneaux qui cassent
            lo = bisect.bisect_left(esc_t, t - SPARK_LIFE)
            hi = bisect.bisect_right(esc_t, t)
            step = max(1, (hi - lo) // 120)
            for e in range(lo, hi, step):
                te, bi, th = game.escapes[e]
                age = t - te
                k = 1 - age / SPARK_LIFE
                col = fx.scale(pal.balls[bi], 0.6 + 0.4 * k)
                for dx, dy, sp in sparks[e]:
                    px = CX + math.cos(th) * R.R0 + (math.cos(th) * 0.7 + dx) * sp * age
                    py = CY + math.sin(th) * R.R0 + (math.sin(th) * 0.7 + dy) * sp * age + 300 * age * age
                    pygame.draw.circle(surf, col, (int(px), int(py)), max(1, int(3 * k)))

            # balles + traînées
            if after is None or after < 0.25:
                for bi in range(R.N_BALLS):
                    col = pal.balls[bi]
                    pts = [game.frames[max(0, fi - back)][bi] for back in range(TRAIL, -1, -1)]
                    for n in range(1, len(pts)):
                        k = n / len(pts)
                        p1 = (CX + pts[n - 1][0], CY + pts[n - 1][1])
                        p2 = (CX + pts[n][0], CY + pts[n][1])
                        w = max(1, int(R.BALL_R * 1.5 * k))
                        pygame.draw.line(surf, fx.scale(col, 0.85 * k), p1, p2, w)
                        glow.line(p1, p2, fx.scale(col, k), w + 8)
                    x, y = game.frames[fi][bi]
                    glow.circle((CX + x, CY + y), R.BALL_R * 2.2, col)
                    pygame.draw.circle(surf, col, (int(CX + x), int(CY + y)), int(R.BALL_R))
                    pygame.draw.circle(surf, WHITE, (int(CX + x - 3), int(CY + y - 3)), 4)

            if after is not None:
                _visualizer(surf, glow, pal, after, spec[f], mono, t)
            glow.apply(surf)

            # compteur
            left = game.total - a
            if after is None or after < 0.8:
                alpha = 1.0 if after is None else 1 - after / 0.8
                size = 128 + (int(26 * (1 - after / 0.8)) if after is not None else 0)
                draw_text(surf, str(left), size, fx.scale(WHITE, alpha), (CX, CY))
            if after is not None and after < 0.5:
                flash = pygame.Surface((WIDTH, HEIGHT))
                flash.fill(fx.scale(WHITE, 0.55 * (1 - after / 0.5)))
                surf.blit(flash, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
            writer.write(surf)
    finally:
        writer.close()

    wav = out_path.with_suffix(".wav")
    write_wav(audio[: int(length * SR)], str(wav))
    mux(str(silent), str(wav), str(out_path))
    silent.unlink()
    wav.unlink()
    return {"drop": round(drop_v, 2), "rings": game.total, "length": round(length, 2),
            "open_ratio": round(info["open"], 2)}


def _space(surf, space, since):
    """Étoiles qui défilent vers l'extérieur après le drop."""
    for x, y, z in space:
        k = 1 + since * 0.08 * z
        px, py = CX + x * k, CY + y * k
        if 0 <= px < WIDTH and 0 <= py < HEIGHT:
            c = int(120 + 120 * z)
            surf.set_at((int(px), int(py)), (c, c, c))


def _visualizer(surf, glow, pal, since, levels, mono, t):
    """Après le drop : barres en couronne (symétriques) + onde de la musique dans le disque."""
    grow = min(1.0, since / 0.5)
    n = len(levels)
    bars = 2 * n
    base = R.R0 + 16
    for b in range(bars):
        i = b if b < n else bars - 1 - b              # miroir gauche / droite
        a = -math.pi / 2 + 2 * math.pi * (b + 0.5) / bars
        lvl = float(levels[i])
        length = (10 + 260 * lvl ** 1.3) * grow
        k = i / max(1, n - 1)
        color = fx.lerp(pal.a, pal.b, k)
        p1 = (CX + math.cos(a) * base, CY + math.sin(a) * base)
        p2 = (CX + math.cos(a) * (base + length), CY + math.sin(a) * (base + length))
        pygame.draw.line(surf, color, p1, p2, 9)
        glow.line(p1, p2, color, 20)
    # deuxième cercle blanc qui s'éloigne au moment du drop
    if since < 1.2:
        r = int(R.R0 + 20 + 90 * since)
        c = fx.scale(WHITE, 1 - since / 1.2)
        pygame.draw.circle(surf, c, (CX, CY), r, 5)
    # onde
    c0 = int(t * SR)
    seg = mono[c0: c0 + 2048]
    if len(seg) == 2048:
        pts = []
        m = 160
        for i in range(m):
            v = float(seg[i * 2048 // m])
            ang = -math.pi / 2 + 2 * math.pi * i / m
            rr = (R.R0 * 0.72 + 70 * v * 2.2) * grow + 1
            pts.append((CX + math.cos(ang) * rr, CY + math.sin(ang) * rr))
        pygame.draw.aalines(surf, WHITE, True, pts)
