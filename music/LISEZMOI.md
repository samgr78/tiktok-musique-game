# Dossier des morceaux

Dépose ici tes morceaux (mp3, wav, m4a, flac, ogg). Ils ne sont jamais envoyés sur GitHub.

Nom conseillé : `Artiste - Titre.mp3` (le titre et l'artiste sont repris dans la vidéo et sur YouTube).

Pour corriger un morceau, ajoute un fichier `.json` du même nom :

```json
{"title": "Titre", "artist": "Artiste", "drop": 61.5, "start": 20}
```

- `drop` : instant du drop en secondes dans le morceau complet (sinon détection automatique)
- `start` : début de l'extrait (sinon 40 s avant le drop)
