"""Assemble une vidéo : simulation des anneaux + musique étouffée/libérée + habillage."""
import bisect
import math
import random
from pathlib import Path

import numpy as np
import pygame

from . import fx, rings as R
from .palette import random_palette
from .track import (SR, choose_clip, detect_drop, energy_curve, load, mix, muffle_filters, mux,
                    open_envelope, write_wav)
from .video import FPS, HEIGHT, WIDTH, VideoWriter, draw_text, fit_size, font

CX, CY = WIDTH // 2, 980
LEAD_S = 0.35            # la cascade finale démarre juste avant le drop
MAX_WARP = 0.15          # recalage temporel maximal (±15 %)
BALL_DRAW_R = 7          # rayon affiché de la balle (plus visible que sa taille physique)
WHITE, BLACK = (255, 255, 255), (0, 0, 0)


def _ping(freq, dur=0.09):
    t = np.arange(int(dur * SR)) / SR
    return np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.025)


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


def make_video(song, out_path: Path, rng: random.Random, demo_samples=None, drop=None,
               log=print) -> dict:
    normal, muffled, drop_v, length = prepare(song, demo_samples, drop)
    target = drop_v - LEAD_S
    if target < 15:
        raise ValueError(f"drop trop tôt dans l'extrait ({drop_v:.1f} s) : indique un autre 'start'")

    # 1) simulation : on cherche une partie dont la cascade tombe au bon moment
    best = None
    for attempt in range(40):
        layout = R.plan(target, random.Random(rng.random()))
        run = R.simulate(layout, seed=rng.randrange(10 ** 9), max_t=target * 1.4 + 10)
        if run.escape is None or run.cascade is None:
            continue
        warp = run.cascade / target
        if best is None or abs(warp - 1) < abs(best[2] - 1):
            best = (layout, run, warp)
        if abs(warp - 1) < 0.03:
            break
    if best is None or abs(best[2] - 1) > MAX_WARP:
        raise RuntimeError("impossible de caler la cascade sur le drop")
    layout, run, warp = best
    log(f"  drop à {drop_v:.1f} s de l'extrait, cascade calée (vitesse x{1 / warp:.3f})")

    to_video = lambda ts: ts / warp
    passes_v = [to_video(t) for t in run.passes]
    escape_v = to_video(run.escape)

    # 2) son : enveloppe étouffé/libéré + petits « tic » de verre à chaque anneau
    env = open_envelope(len(normal), passes_v, escape_v)
    sfx = np.zeros(len(normal))
    for k, t in enumerate(passes_v):
        s = _ping(1800 + 40 * k) * 0.08
        i = int(t * SR)
        seg = s[: max(0, len(sfx) - i)]
        sfx[i:i + len(seg)] += seg
    audio = mix(normal, muffled, env, np.stack([sfx, sfx], axis=1))
    energy = energy_curve(normal, FPS)
    env_frames = env[:: SR // FPS]

    # 3) images
    pal = random_palette(rng)
    bg = fx.background(pal, random.Random(rng.random()), pattern="dots")
    glow = fx.GlowLayer()
    surf = pygame.Surface((WIDTH, HEIGHT))
    silent = out_path.with_suffix(".silent.mp4")
    writer = VideoWriter(str(silent))
    n_frames = int(length * FPS)
    title = song.title if song else "Demo Track"
    artist = song.artist if song else "Generated"
    try:
        for f in range(n_frames):
            tv = f / FPS
            ts = tv * warp
            i = min(len(run.times) - 1, bisect.bisect_left(run.times, ts))
            bx, by = run.ball[i]
            e = energy[min(f, len(energy) - 1)] * env_frames[min(f, len(env_frames) - 1)]
            surf.blit(bg, (0, 0))
            glow.clear()
            n_left = sum(1 for p in passes_v if p > tv)
            for k in range(R.N_RINGS):
                pv = passes_v[k] if k < len(passes_v) else 1e9
                color = pal.ring(k, R.N_RINGS)
                if pv <= tv:
                    fx.shards(surf, (CX, CY), R.radius(k), color, tv - pv, k * 131 + 7, n=10, life=0.8)
                    continue
                ang = layout.phases[k] + R.OMEGA * ts
                gap = layout.gaps[k]
                r = R.radius(k)
                start, stop = -(ang + 2 * math.pi - gap / 2), -(ang + gap / 2)
                c = fx.scale(color, 0.7 + 0.5 * e)
                g = fx.scale(color, 0.5 + 0.6 * e)
                glow.arc((CX, CY), r, start, stop, g, 12)
                rect = pygame.Rect(0, 0, 2 * r, 2 * r)
                rect.center = (CX, CY)
                pygame.draw.arc(surf, c, rect, start, stop, 4)
            # traînée + balle
            for back in range(1, 7):
                j = max(0, i - back * 2)
                px, py = run.ball[j]
                glow.circle((CX + px, CY + py), BALL_DRAW_R + 6 - back, fx.scale(WHITE, 1 - back / 7))
            if escape_v is not None and tv > escape_v:
                _visualizer(surf, glow, pal, tv - escape_v, energy, f)
            glow.apply(surf)
            if escape_v is None or tv < escape_v + 1.0:
                fx.draw_ball(surf, pal.ball, (int(CX + bx), int(CY + by)), BALL_DRAW_R)
            _hud(surf, pal, title, artist, n_left, tv, escape_v, e)
            writer.write(surf)
    finally:
        writer.close()

    wav = out_path.with_suffix(".wav")
    write_wav(audio[: int(length * SR)], str(wav))
    mux(str(silent), str(wav), str(out_path))
    silent.unlink()
    wav.unlink()
    return {"drop_in_clip": round(drop_v, 2), "escape": round(escape_v, 2), "length": round(length, 2),
            "warp": round(1 / warp, 4)}


def _hud(surf, pal, title, artist, n_left, tv, escape_v, energy):
    accent = pal.ring(0, 2)
    # titre (zone haute, sous l'interface YouTube)
    size = int(78 + 6 * energy)
    draw_text(surf, "CAN THE BALL ESCAPE?", fit_size("CAN THE BALL ESCAPE?", WIDTH - 120, size),
              WHITE, (WIDTH // 2, 250), outline=BLACK, outline_px=4)
    credit = f"{artist} — {title}" if artist else title
    cs = fit_size(credit, WIDTH - 260, 34)
    w = font(cs).size(credit)[0]
    fx.panel(surf, (WIDTH // 2 - w // 2 - 30, 318, w + 60, 56), (10, 10, 20), 220, accent, radius=28)
    draw_text(surf, credit, cs, WHITE, (WIDTH // 2, 346))
    # compteur d'anneaux restants
    if n_left:
        draw_text(surf, f"{n_left} RINGS LEFT", 40, fx.lerp(accent, WHITE, 0.5), (WIDTH // 2, 1520),
                  outline=BLACK, outline_px=3)
    # évasion : flash puis message
    if escape_v is not None and tv >= escape_v:
        k = tv - escape_v
        if k < 0.35:
            flash = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            flash.fill((255, 255, 255, int(200 * (1 - k / 0.35))))
            surf.blit(flash, (0, 0))
        pop = min(1.0, k / 0.25)
        draw_text(surf, "ESCAPED!", int(60 + 70 * pop), WHITE, (WIDTH // 2, 980), outline=accent, outline_px=6)
        if k > 2.0:
            txt = "Subscribe for more songs"
            w = font(36).size(txt)[0]
            fx.panel(surf, (WIDTH // 2 - w // 2 - 34, 1100, w + 68, 64), (10, 10, 20), 230, accent, radius=32)
            draw_text(surf, txt, 36, WHITE, (WIDTH // 2, 1132))


def _visualizer(surf, glow, pal, since, energy, f, bars=72):
    """Après l'évasion : couronne de barres qui bat au rythme de la musique."""
    grow = min(1.0, since / 0.6)
    base = 300
    for b in range(bars):
        a = 2 * math.pi * b / bars + since * 0.3
        j = min(len(energy) - 1, f + (b % 6))          # léger décalage = mouvement d'onde
        lvl = float(energy[j]) * (0.55 + 0.45 * math.sin(b * 1.7 + f * 0.25) ** 2)
        length = (20 + 190 * lvl) * grow
        color = pal.ring(b % R.N_RINGS, R.N_RINGS)
        p1 = (CX + math.cos(a) * base, CY + math.sin(a) * base)
        p2 = (CX + math.cos(a) * (base + length), CY + math.sin(a) * (base + length))
        pygame.draw.line(surf, color, p1, p2, 8)
        glow.line(p1, p2, color, 22)
