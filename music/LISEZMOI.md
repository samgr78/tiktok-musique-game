# Dossier des morceaux et de leurs timecodes

Dépose ici tes morceaux (mp3, wav, m4a, flac, ogg), nommés `Artiste - Titre.mp3`.
Ils ne sont jamais envoyés sur GitHub.

Chaque morceau a besoin de **timecodes** :
- l'extrait à utiliser (`start` → `end`, 59 s maximum) ;
- les passages où la musique est **normale** (`normal`). Pendant ces passages, la balle casse les anneaux. Le reste du temps, la musique est étouffée et la balle rebondit dans le cercle.

Les temps se comptent dans le morceau complet, comme dans ton lecteur. On peut les écrire en secondes (`62.5`) ou en minutes (`"1:02.5"`).

## Option 1 : un fichier par morceau

`music/Artiste - Titre.json`, à côté de `music/Artiste - Titre.mp3` :

```json
{
  "start": "1:00",
  "end": "1:47",
  "normal": [
    ["1:01", "1:06"],
    ["1:09", "1:13"],
    ["1:17", "1:23"],
    ["1:25", "1:30"]
  ]
}
```

## Indiquer le drop (fin des anneaux)

Ajoute `"drop"` pour que le compteur tombe à 0 pile à ce moment :

```json
{
  "start": "0:36",
  "end": "1:35",
  "drop": "1:15",
  "normal": [
    ["0:36", "0:43"],
    ["0:51", "1:03"]
  ]
}
```

- Entre le dernier passage normal et le drop, le son reste étouffé et la balle rebondit. Ça fait monter la tension.
- Environ 1,3 s avant le drop, la balle casse tous les anneaux restants en une cascade très rapide.
- Au drop, la musique repasse en son normal sans interruption jusqu'à `end`, avec le visualiseur.
- Sans `end`, la vidéo continue 12 s après le drop (59 s au total maximum).
- Sans `drop`, les anneaux se terminent à la fin du dernier passage normal.

## Option 2 : un seul fichier pour tous les morceaux

`music/timecodes.json` :

```json
{
  "Artiste - Titre.mp3": {"start": "1:00", "end": "1:47", "normal": [["1:01", "1:06"], ["1:09", "1:13"]]},
  "Autre Artiste - Autre Titre.mp3": {"start": 45, "end": 92, "normal": [[46, 52], [54.5, 60]]}
}
```

Si les deux existent, le fichier du morceau est prioritaire.

## Bon à savoir

- Fin de vidéo : quand le dernier passage normal se termine, il ne reste plus d'anneaux. La musique continue alors sans interruption jusqu'à `end`, avec un visualiseur qui bat au rythme de la musique (barres autour du cercle et onde dans le disque).
- Si `start` manque, l'extrait commence 2 s avant le premier passage normal. Si `end` manque, il finit 12 s après le dernier passage normal (visualiseur), sans dépasser 59 s.
- Pour la formule de la vidéo d'exemple : des passages normaux de 4 à 8 s, séparés par des pauses étouffées de 1,5 à 3 s.
- Tu peux aussi corriger le titre ou l'artiste affichés sur YouTube : `"title": "...", "artist": "..."`.
- `python main.py --list` vérifie tous les fichiers de timecodes sans générer de vidéo.
