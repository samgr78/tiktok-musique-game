# tiktok-musique-game — « Can the ball escape? »

Ce projet génère des YouTube Shorts verticaux (1080×1920, moins de 60 s). Une balle part du centre de 36 anneaux qui tournent. La musique reste étouffée, puis s'ouvre quelques secondes à chaque anneau traversé. Au moment du drop, la balle traverse les 12 derniers anneaux d'un seul coup et la musique repart à plein volume.

## Installation (Mac)

```
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
brew install ffmpeg
cp .env.example .env
```

## Utilisation

```
python main.py --demo
python main.py --list
python main.py
python main.py --song "music/Artiste - Titre.mp3" --drop 61.5
python main.py --publish --dry-run
python main.py --publish
```

| Commande | Effet |
|---|---|
| `--demo` | vidéo test avec un morceau synthétique, sans fichier audio |
| `--list` | morceaux trouvés et drop détecté |
| *(aucune option)* | une vidéo par nouveau morceau de `music/` |
| `--song` / `--drop` | un seul morceau, avec le drop indiqué à la main |
| `--force` | régénère les vidéos déjà faites |
| `--publish` | programme les vidéos non publiées sur YouTube, une par jour à `PUBLISH_TIME` |

Les vidéos sont écrites dans `output/`. Le fichier `output/queue.json` évite de générer ou de publier deux fois la même vidéo.

## Morceaux

Mets tes morceaux dans `music/` en les nommant `Artiste - Titre.mp3`. Les détails sont dans `music/LISEZMOI.md`. Le dossier n'est jamais envoyé sur GitHub.

## Droits musicaux

Les vidéos font moins de 60 s et créditent l'artiste dans le titre et la description. Sur YouTube, une musique protégée déclenche en général une revendication Content ID : la vidéo reste en ligne, mais la monétisation revient aux ayants droit. Certains labels bloquent leurs titres, et dans ce cas il faut passer à un autre morceau.

## Organisation des fichiers

- `musique/track.py` : chargement, détection du drop, extrait, son étouffé ou ouvert, mixage
- `musique/rings.py` : planification des ouvertures et physique de la balle (pymunk)
- `musique/render.py` : rendu néon, interface, visualiseur, assemblage vidéo et audio
- `musique/captions.py` : titre, description et tags YouTube en anglais
- `musique/publish.py` : file de publication YouTube via Zernio
