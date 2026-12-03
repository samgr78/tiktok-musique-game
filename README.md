# tiktok-musique-game — « Can the ball escape? »

Ce projet génère des YouTube Shorts verticaux (1080×1920, moins de 60 s) **scriptés sur la musique**. Une balle rebondit dans un cercle entouré de milliers d'anneaux fins, sur un décor spatial généré (ciel, nébuleuse, lune, planète).

- Pendant les passages que tu indiques comme « normaux », la musique joue normalement et la balle casse les anneaux en continu. Les ouvertures forment des bras en spirale et un halo s'allume autour du cercle.
- Le reste du temps, la musique est étouffée et la balle rebondit à l'intérieur (vraie physique). Le premier anneau casse pile au timecode suivant.
- Le compteur au centre affiche les anneaux restants et tombe à 0 à la fin du dernier passage normal. La musique continue ensuite sans interruption avec un visualiseur (barres en couronne et onde) jusqu'à la fin de l'extrait.

Les timecodes se mettent dans un fichier JSON, un par morceau ou un pour tous : voir `music/LISEZMOI.md`.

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
python main.py --song "music/Artiste - Titre.mp3"
python main.py --publish --dry-run
python main.py --publish
```

| Commande | Effet |
|---|---|
| `--demo` | vidéo test avec un morceau synthétique, sans fichier audio |
| `--list` | morceaux trouvés et vérification de leurs timecodes |
| *(aucune option)* | une vidéo par nouveau morceau de `music/` qui a des timecodes |
| `--song` | un seul morceau |
| `--force` | régénère les vidéos déjà faites |
| `--publish` | programme les vidéos non publiées sur YouTube, une par jour à `PUBLISH_TIME` |

Les vidéos sont écrites dans `output/`. Le fichier `output/queue.json` évite de générer ou de publier deux fois la même vidéo.

## Morceaux

Mets tes morceaux dans `music/` en les nommant `Artiste - Titre.mp3`. Les détails sont dans `music/LISEZMOI.md`. Le dossier n'est jamais envoyé sur GitHub.

## Droits musicaux

Les vidéos font moins de 60 s et créditent l'artiste dans le titre et la description. Sur YouTube, une musique protégée déclenche en général une revendication Content ID : la vidéo reste en ligne, mais la monétisation revient aux ayants droit. Certains labels bloquent leurs titres, et dans ce cas il faut passer à un autre morceau.

## Organisation des fichiers

- `musique/track.py` : morceaux, lecture des timecodes JSON, extrait, son étouffé ou normal, mixage
- `musique/rings.py` : partie scriptée (rebonds physiques pendant les pauses, cassage des anneaux pendant les passages normaux)
- `musique/background.py` : décor spatial généré (4 ambiances)
- `musique/render.py` : rendu des anneaux, du halo, de la balle et du compteur, assemblage vidéo et audio
- `musique/captions.py` : titre, description et tags YouTube en anglais
- `musique/publish.py` : file de publication YouTube via Zernio
