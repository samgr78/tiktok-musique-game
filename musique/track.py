"""Musique : morceaux, timecodes du script, extrait, version étouffée et mixage.

Chaque morceau est « scripté » : un fichier JSON donne l'extrait à utiliser et
les passages où la musique est normale (la balle casse des anneaux). Le reste
du temps, la musique est étouffée (la balle rebondit à l'intérieur).

Deux façons d'écrire les timecodes (temps du morceau complet, en secondes ou "m:ss.s") :
  - music/Artiste - Titre.json  (fichier à côté du morceau)
  - music/timecodes.json        ({"Artiste - Titre.mp3": {...}, ...})

    {"start": "1:02", "end": "1:48",
     "normal": [["1:02", "1:08.5"], ["1:10", "1:17"], ["1:19.5", "1:30"]]}
"""
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SR = 44100
MAX_CLIP_S = 59.0          # YouTube Shorts : rester sous 1 minute (sinon blocage si revendication)
OUTRO_S = 12.0             # fin par défaut : visualiseur pendant 12 s après le dernier anneau
FADE_S = 0.12              # fondu entre son étouffé et son normal
AUDIO_EXT = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg")
GENERAL_FILE = "timecodes.json"


def parse_time(v) -> float:
    """12.5, "12.5", "1:02", "1:02.5" ou "0:01:02" → secondes."""
    if isinstance(v, (int, float)):
        return float(v)
    parts = [float(p) for p in str(v).strip().split(":")]
    s = 0.0
    for p in parts:
        s = s * 60 + p
    return s


@dataclass
class Song:
    path: Path
    title: str
    artist: str
    start: float | None = None                 # début de l'extrait (temps du morceau)
    end: float | None = None                   # fin de l'extrait
    normal: list[tuple[float, float]] = field(default_factory=list)   # passages en son normal
    drop: float | None = None                  # fin des anneaux (son normal ensuite jusqu'à la fin)

    @property
    def key(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", f"{self.artist}-{self.title}".lower()).strip("-")

    @property
    def scripted(self) -> bool:
        return bool(self.normal)


class TimecodeError(ValueError):
    pass


def read_json(path: Path) -> dict:
    """Lit un fichier de timecodes avec un message clair en cas d'erreur.
    Tolère le BOM (Bloc-notes) et les guillemets typographiques “ ” (TextEdit)."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise TimecodeError(f"{path.name} n'est pas un fichier texte (enregistré en RTF ou fichier caché ?)")
    text = text.replace("\u201c", '"').replace("\u201d", '"').replace("\u00ab", '"').replace("\u00bb", '"')
    if not text.strip():
        raise TimecodeError(f"{path.name} est vide")
    if text.lstrip().startswith("{\\rtf"):
        raise TimecodeError(f"{path.name} est enregistré en texte enrichi (RTF) : "
                            "dans TextEdit, Format > Convertir au format texte, puis réenregistre")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        line = text.splitlines()[exc.lineno - 1] if exc.lineno <= len(text.splitlines()) else ""
        raise TimecodeError(f"{path.name}, ligne {exc.lineno} : JSON invalide ({exc.msg})\n"
                            f"      → {line.strip()}")


def _meta_for(f: Path, general: dict) -> dict:
    side = f.with_suffix(".json")
    if side.exists():
        return read_json(side)
    for name in (f.name, f.stem):
        if name in general:
            return general[name]
    return {}


def find_songs(folder: Path) -> list[Song]:
    general = {}
    gpath = folder / GENERAL_FILE
    if gpath.exists():
        try:
            general = read_json(gpath)
        except TimecodeError as exc:
            print(f"  ✗ {exc}")
    songs = []
    for f in sorted(folder.iterdir()):
        # ignore les fichiers cachés (ex. « ._Titre.mp3 » créés par macOS sur clé USB)
        if f.name.startswith(".") or f.suffix.lower() not in AUDIO_EXT:
            continue
        try:
            meta = _meta_for(f, general)
        except TimecodeError as exc:
            print(f"  ✗ {exc}")
            continue
        artist, _, title = f.stem.partition(" - ")
        if not title:
            artist, title = "", f.stem
        normal = sorted((parse_time(a), parse_time(b)) for a, b in meta.get("normal", []))
        songs.append(Song(
            f, meta.get("title", title.strip()), meta.get("artist", artist.strip()),
            parse_time(meta["start"]) if "start" in meta else None,
            parse_time(meta["end"]) if "end" in meta else None,
            normal,
            parse_time(meta["drop"]) if "drop" in meta else None))
    return songs


def clip_script(song: Song, duration: float):
    """Extrait [début, fin], passages normaux et drop, exprimés en temps de l'extrait."""
    if not song.normal:
        raise ValueError("pas de timecodes 'normal' : ajoute-les dans le JSON du morceau")
    start = song.start if song.start is not None else max(0.0, song.normal[0][0] - 2.0)
    last = song.drop if song.drop is not None else song.normal[-1][1]
    end = song.end if song.end is not None else min(duration, last + OUTRO_S, start + MAX_CLIP_S)
    end = min(end, duration)
    if end - start > MAX_CLIP_S:
        print(f"  ! extrait de {end - start:.1f} s : coupé à {MAX_CLIP_S:.0f} s (limite YouTube Shorts)")
        end = start + MAX_CLIP_S
    segs = []
    for a, b in song.normal:
        a, b = max(a, start) - start, min(b, end) - start
        if b - a > 0.2:
            segs.append((a, b))
    if not segs:
        raise ValueError("aucun passage 'normal' dans l'extrait [start, end]")
    drop = None
    if song.drop is not None:
        drop = song.drop - start
        if not 3.0 <= drop <= end - start:
            raise ValueError(f"drop ({song.drop:.1f} s) en dehors de l'extrait [start, end]")
        segs = [(a, min(b, drop)) for a, b in segs if a < drop - 0.2]
    return start, end, segs, drop


def load(path: Path, filters: str | None = None) -> np.ndarray:
    """Décode le fichier en stéréo float32 (ffmpeg), avec filtres audio optionnels."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(path)]
    if filters:
        cmd += ["-af", filters]
    cmd += ["-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()


def muffle_filters() -> str:
    """Son « étouffé », comme entendu à travers un mur."""
    return "lowpass=f=420,lowpass=f=420,volume=0.85"


def script_envelope(n_samples: int, segments: list[tuple[float, float]]) -> np.ndarray:
    """0 = étouffé, 1 = normal, avec un court fondu à chaque bascule."""
    t = np.arange(n_samples) / SR
    env = np.zeros(n_samples)
    for a, b in segments:
        up = np.clip((t - a) / FADE_S + 0.5, 0, 1)
        down = np.clip((b - t) / FADE_S + 0.5, 0, 1)
        np.maximum(env, np.minimum(up, down), out=env)
    return env


def mix(normal: np.ndarray, muffled: np.ndarray, env: np.ndarray):
    """Mélange à puissance constante entre version étouffée et normale."""
    n = min(len(normal), len(muffled), len(env))
    e = env[:n, None]
    out = normal[:n] * np.sin(e * np.pi / 2) + muffled[:n] * np.cos(e * np.pi / 2)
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


def mux(video: str, wav: str, out: str):
    """Ajoute la bande-son (volume normalisé à -14 LUFS, niveau YouTube)."""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", wav,
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR),
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                    "-movflags", "+faststart", out], check=True)
