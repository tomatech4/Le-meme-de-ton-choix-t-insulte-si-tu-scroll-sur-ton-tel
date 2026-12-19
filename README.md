# 👀 Meme Focus

**Tu lâches ton travail pour scroller sur ton téléphone ? Le mème de ton choix t'engueule.**

Le script lit ta webcam et suit tes yeux en temps réel :

- 🟢 tu regardes ton écran : yeux **verts**, « AU TRAVAIL », tout va bien ;
- 🔴 tu baisses les yeux vers ton téléphone : yeux **rouges**, et un de tes mèmes surgit à l'écran avec le son.

Les mèmes passent les uns après les autres, dans l'ordre (ou au hasard).

**C'est toi qui choisis qui t'engueule** : ton mème préféré, une réplique de film, ta mère, ton boss... Tu mets les vidéos que tu veux dans le dossier `memes/`, et c'est elles qui surgissent.

> ⚠️ Aucune vidéo n'est fournie : chacun met ses propres extraits.

---

## Installation (Windows)

1. **Python 3.10 ou plus récent** : <https://www.python.org/downloads/> (coche « Add Python to PATH »).
2. **FFmpeg** (pour lire les vidéos), dans un terminal :
   ```
   winget install Gyan.FFmpeg
   ```
   Puis ferme et rouvre le terminal.
3. **Les dépendances**, dans le dossier du projet :
   ```
   pip install -r requirements.txt
   ```
4. **Tes mèmes** : mets tes vidéos dans `memes/`, nommées `1.mp4`, `2.mp4`, `3.mp4`... (formats acceptés : mp4, mov, webm, mkv, avi). Des extraits courts, de 1 à 5 secondes, c'est le mieux.

Sur macOS ou Linux, ça marche aussi : installe FFmpeg avec `brew install ffmpeg` ou `sudo apt install ffmpeg`, puis lance `python3 meme_focus.py`.

## Lancement

Double-clique sur `LANCER.bat`, ou :

```
python meme_focus.py
```

Au premier lancement, le modèle de détection du visage (MediaPipe, environ 4 Mo) se télécharge tout seul.

**Pendant les 2 premières secondes, regarde ton écran sans bouger** : le script retient ta position « au travail ». Pour éviter que le clavier ne déclenche les mèmes, regarde ensuite ton clavier et appuie sur `K` pour mémoriser cette position. Le téléphone doit être tenu plus bas que le clavier pour être distingué.

## Touches (dans la fenêtre webcam)

| Touche | Action |
|---|---|
| `C` | Recalibrer (regarde ton écran puis appuie) |
| `K` | Mémoriser la position du clavier comme zone neutre |
| `+` / `-` | Plus / moins sensible |
| `M` | Lancer un mème à la main (pour tester) |
| `D` | Afficher les valeurs de détection |
| `Q` ou `Échap` | Quitter |

## Options

| Option | Effet |
|---|---|
| `--hasard` | Mèmes dans un ordre aléatoire |
| `--enchaine` | Si tu restes sur ton téléphone, les mèmes s'enchaînent sans pause |
| `--camera 1` | Forcer une webcam précise (sinon, la première qui marche est prise automatiquement) |
| `--ecran 1` | Écran où s'ouvre la fenêtre webcam (par défaut, le 2e écran s'il existe) |

Exemple : `python meme_focus.py --hasard --enchaine`

Le mème apparaît toujours sur l'écran où se trouve la fenêtre webcam. Déplace-la et il suit.

## Comment ça marche

- [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) repère 478 points du visage, dont les iris, et estime où regardent les yeux.
- Le script combine deux signaux : **les yeux qui descendent** et **la tête qui se baisse**. Il les compare à ta position calibrée.
- Regarder en haut ou tourner la tête ne déclenche rien. Il faut regarder **vers le bas** pendant environ une demi-seconde, donc les clignements d'yeux sont ignorés.
- Les vidéos sont jouées avec `ffplay`, dans une fenêtre sans bordure, toujours au premier plan.

## Problèmes fréquents

- **« Webcam introuvable »** ou **mauvaise webcam** (capture OBS, caméra virtuelle...) : essaie `--camera 1`, `--camera 2`... et ferme les autres applis qui utilisent la webcam (Teams, Discord, OBS...).
- **Ça se déclenche trop ou pas assez** : appuie sur `D` pour voir le score, puis règle avec `+` ou `-`. Recalibre avec `C` si tu as bougé ta chaise.
- **« ffplay introuvable »** : FFmpeg n'est pas installé, ou le terminal n'a pas été rouvert après l'installation.

---

Code sous licence MIT, fais-en ce que tu veux.
