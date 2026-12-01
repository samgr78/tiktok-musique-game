"""Traitement de la musique : chargement, détection du drop, extrait < 1 min,
version étouffée et mixage « étouffé / libéré » selon les passages de la balle."""
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SR = 44100
MAX_CLIP_S = 50.0          # YouTube Shorts : rester sous 1 minute (sinon blocage si revendication)
PRE_DROP_S = 30.0          # durée de la montée en tension avant le drop
POST_DROP_S = 16.0         # visualiseur après le drop
MIN_PRE_DROP_S = 20.0
OPEN_HOLD_S = 1.6          # la musique reste « libérée » ce temps après un passage d'anneau
OPEN_RELEASE_S = 0.9       # puis redevient étouffée progressivement
OPEN_ATTACK_S = 0.06
AUDIO_EXT = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg")


@dataclass
class Song:
    path: Path
    title: str
    artist: str
    drop: float | None = None        # instant du drop (s) si indiqué à la main
    start: float | None = None       # début de l'extrait (s) si indiqué à la main

    @property
    def key(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", f"{self.artist}-{self.title}".lower()).strip("-")


def find_songs(folder: Path) -> list[Song]:
    """Morceaux du dossier music/. Métadonnées : fichier .json du même nom
    ({"title", "artist", "drop", "start"}), sinon nom « Artiste - Titre.mp3 »."""
    songs = []
    for f in sorted(folder.iterdir()):
        if f.suffix.lower() not in AUDIO_EXT:
            continue
        meta = {}
        side = f.with_suffix(".json")
        if side.exists():
            meta = json.loads(side.read_text(encoding="utf-8"))
        artist, _, title = f.stem.partition(" - ")
        if not title:
            artist, title = "", f.stem
        songs.append(Song(f, meta.get("title", title.strip()), meta.get("artist", artist.strip()),
                          meta.get("drop"), meta.get("start")))
    return songs


def load(path: Path, filters: str | None = None) -> np.ndarray:
    """Décode le fichier en stéréo float32 (ffmpeg), avec filtres audio optionnels."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(path)]
    if filters:
        cmd += ["-af", filters]
    cmd += ["-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()


def _smooth(x, n):
    return np.convolve(x, np.ones(n) / n, mode="same") if n > 1 else x


def detect_drop(samples: np.ndarray, min_t=MIN_PRE_DROP_S, tail=12.0) -> float:
    """Instant du drop : plus forte hausse d'énergie dans les basses entre les
    4 s précédentes et les 3 s suivantes."""
    mono = samples.mean(axis=1)
    hop = int(0.05 * SR)
    # basses : moyenne glissante courte = filtre passe-bas grossier (~ < 300 Hz)
    bass = _smooth(mono, 120)
    frames = len(bass) // hop
    energy = np.sqrt(np.mean(bass[: frames * hop].reshape(frames, hop) ** 2, axis=1))
    energy = _smooth(energy, 6)
    fps = 1 / 0.05
    after, before = int(3 * fps), int(4 * fps)
    best, best_t = 0.0, None
    for i in range(int(min_t * fps), frames - int(tail * fps)):
        a = energy[i:i + after].mean()
        b = energy[i - before:i].mean() + 1e-4
        # hausse absolue (le drop est le moment le plus fort) pondérée par la hausse relative
        score = (a - b) * np.sqrt(a / b)
        if score > best:
            best, best_t = score, i
    if best_t is None:
        return min(PRE_DROP_S, len(mono) / SR / 2)
    # recalage sur la plus forte attaque dans ± 0,5 s
    lo, hi = max(1, best_t - 10), min(frames - 1, best_t + 10)
    rise = np.diff(energy[lo - 1:hi])
    return (lo + int(np.argmax(rise))) / fps


def choose_clip(duration: float, drop: float, start: float | None = None) -> tuple[float, float]:
    """Extrait [début, fin] de moins d'une minute : ~30 s avant le drop, ~16 s après."""
    if start is None:
        start = max(0.0, drop - PRE_DROP_S)
    end = min(duration, start + MAX_CLIP_S, drop + POST_DROP_S)
    return start, end


def muffle_filters() -> str:
    """Son « étouffé », comme entendu à travers un mur."""
    return "lowpass=f=420,lowpass=f=420,volume=0.85"


def open_envelope(n_samples: int, events: list[float], fully_open_at: float | None) -> np.ndarray:
    """0 = étouffé, 1 = normal. Chaque passage d'anneau ouvre le son quelques secondes ;
    après l'évasion (fully_open_at), le son reste normal."""
    rate = 100                                   # calcul à 100 Hz puis interpolation
    n = int(n_samples / SR * rate) + 2
    env = np.zeros(n)
    for t in events:
        i0 = int(t * rate)
        a = max(1, int(OPEN_ATTACK_S * rate))
        h = int(OPEN_HOLD_S * rate)
        r = int(OPEN_RELEASE_S * rate)
        shape = np.concatenate([np.linspace(0, 1, a), np.ones(h), np.linspace(1, 0, r)])
        seg = env[i0:i0 + len(shape)]
        np.maximum(seg, shape[: len(seg)], out=seg)
    if fully_open_at is not None:
        i0 = int(fully_open_at * rate)
        env[i0:] = 1.0
        ramp = int(0.1 * rate)
        env[max(0, i0 - ramp):i0] = np.maximum(env[max(0, i0 - ramp):i0],
                                               np.linspace(0, 1, i0 - max(0, i0 - ramp)))
    x = np.arange(n_samples) / SR * rate
    return np.interp(x, np.arange(n), env)


def mix(normal: np.ndarray, muffled: np.ndarray, env: np.ndarray, sfx: np.ndarray | None = None):
    """Mélange à puissance constante entre version étouffée et normale."""
    n = min(len(normal), len(muffled), len(env))
    e = env[:n, None]
    out = normal[:n] * np.sin(e * np.pi / 2) + muffled[:n] * np.cos(e * np.pi / 2)
    if sfx is not None:
        out[: len(sfx)] += sfx[:n, None] if sfx.ndim == 1 else sfx[:n]
    peak = np.max(np.abs(out)) or 1
    return out / max(1.0, peak / 0.95)


def write_wav(samples: np.ndarray, path: str):
    import wave
    data = (np.clip(samples, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())


def energy_curve(samples: np.ndarray, fps: int) -> np.ndarray:
    """Énergie de la musique par image vidéo (0-1), pour faire pulser l'image."""
    mono = np.abs(samples.mean(axis=1))
    hop = SR // fps
    frames = len(mono) // hop
    e = mono[: frames * hop].reshape(frames, hop).mean(axis=1)
    e = e / (np.percentile(e, 98) + 1e-6)
    return np.clip(e, 0, 1)


def mux(video: str, wav: str, out: str):
    """Ajoute la bande-son (volume normalisé à -14 LUFS, niveau YouTube)."""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", wav,
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR),
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                    "-movflags", "+faststart", out], check=True)
