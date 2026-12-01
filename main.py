"""Génère des Shorts « Can the ball escape? » à partir des morceaux du dossier music/,
puis peut les programmer sur YouTube (un par jour) via Zernio.

Exemples :
    python main.py --demo                       # morceau de démo généré, sans fichier audio
    python main.py --list                       # morceaux trouvés et drop détecté
    python main.py                              # génère une vidéo par nouveau morceau de music/
    python main.py --song "music/Artiste - Titre.mp3" --drop 61.5
    python main.py --publish --dry-run          # aperçu de la programmation
    python main.py --publish                    # génère puis programme (1 vidéo / jour)
"""
import argparse
import json
import os
import random
import time
from pathlib import Path

from musique.captions import youtube_description, youtube_tags, youtube_title
from musique.track import Song, detect_drop, find_songs, load


def load_dotenv(path=".env"):
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def load_queue(out: Path) -> list[dict]:
    p = out / "queue.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def save_queue(out: Path, queue: list[dict]):
    (out / "queue.json").write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")


def generate(song: Song | None, out: Path, queue: list[dict], drop=None, demo=False):
    from musique import demo_track
    from musique.render import make_video

    key = "demo" if demo else song.key
    title = "Demo Track" if demo else song.title
    artist = "" if demo else song.artist
    video_name = f"{key}.mp4"
    print(f"▶ {artist + ' — ' if artist else ''}{title}")
    t0 = time.time()
    info = make_video(None if demo else song, out / video_name, random.Random(key),
                      demo_samples=demo_track.render() if demo else None, drop=drop)
    print(f"  ✓ {out / video_name} ({time.time() - t0:.0f}s)")
    entry = {"key": key, "title": title, "artist": artist, "video": video_name, **info,
             "youtube_title": youtube_title(title, artist),
             "youtube_description": youtube_description(title, artist, len(queue)),
             "youtube_tags": youtube_tags(title, artist)}
    old = next((e for e in queue if e["key"] == key), None)
    if old:
        entry = {**old, **{k: v for k, v in entry.items()}}
        queue.remove(old)
    queue.append(entry)


def main():
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--music", default="music", help="dossier des morceaux")
    ap.add_argument("--out", default="output")
    ap.add_argument("--song", help="ne traiter que ce fichier")
    ap.add_argument("--drop", type=float, help="instant du drop en secondes (sinon détection auto)")
    ap.add_argument("--demo", action="store_true", help="morceau de démo généré")
    ap.add_argument("--list", action="store_true", help="lister les morceaux et leur drop")
    ap.add_argument("--force", action="store_true", help="régénérer même si la vidéo existe")
    ap.add_argument("--publish", action="store_true", help="programmer sur YouTube via Zernio")
    ap.add_argument("--dry-run", action="store_true", help="avec --publish : afficher sans publier")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    music = Path(args.music)
    music.mkdir(exist_ok=True)
    queue = load_queue(out)

    if args.demo:
        generate(None, out, queue, demo=True)
        save_queue(out, queue)
    else:
        songs = find_songs(music)
        if args.song:
            songs = [s for s in songs if s.path.resolve() == Path(args.song).resolve()] or \
                    find_songs(Path(args.song).parent)
            songs = [s for s in songs if s.path.name == Path(args.song).name]
        if args.list:
            for s in songs:
                drop = s.drop if s.drop else detect_drop(load(s.path))
                src = "indiqué" if s.drop else "détecté"
                print(f"  {s.artist or '?'} — {s.title} : drop à {drop:.1f} s ({src})")
            return
        if not songs:
            print(f"Aucun morceau dans {music}/ (formats : mp3, wav, m4a, flac, ogg). "
                  "Essaie : python main.py --demo")
        done = {e["key"] for e in queue if (out / e["video"]).exists()}
        for s in songs:
            if s.key in done and not args.force:
                print(f"= {s.artist} — {s.title} : déjà générée")
                continue
            try:
                generate(s, out, queue, drop=args.drop)
            except Exception as exc:
                print(f"  ✗ {s.title} : {exc}")
            save_queue(out, queue)

    if args.publish:
        from musique.publish import publish_queue
        print("\nProgrammation YouTube…")
        n = publish_queue(out, dry_run=args.dry_run)
        print(f"\n{n} vidéo(s) programmée(s).")


if __name__ == "__main__":
    main()
