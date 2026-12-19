"""
MEME FOCUS - si tu regardes ton telephone, le meme de ton choix t'engueule.

Mets tes videos dans le dossier memes/ puis lance : python meme_focus.py

Touches (dans la fenetre webcam) :
  C       recalibrer (regarde ton ecran puis appuie)
  + / -   plus / moins sensible
  M       declencher un meme a la main (test)
  D       afficher / cacher les valeurs de debug
  Q / Echap  quitter

Options :
  --hasard     memes dans un ordre aleatoire (par defaut : 1, 2, 3... dans l'ordre)
  --enchaine   si tu restes sur ton tel, les memes s'enchainent sans relever la tete
  --camera N   forcer une webcam (par defaut : la premiere qui marche)
  --ecran N    ecran ou s'ouvre la fenetre webcam (1, 2... ; par defaut le 2e ecran)
               Le meme apparait toujours sur l'ecran ou se trouve la fenetre webcam.
"""
import argparse
import math
import random
import shutil
import subprocess
import sys
import urllib.request
import time
from collections import deque
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python import vision

DOSSIER = Path(__file__).resolve().parent
DOSSIER_MEMES = DOSSIER / "memes"
MODELE = DOSSIER / "face_landmarker.task"
URL_MODELE = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/"
              "face_landmarker/float16/1/face_landmarker.task")
EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv", ".avi"}

VERT = (80, 255, 80)
ROUGE = (40, 40, 255)

# indices iris (FaceMesh 478 points)
IRIS_GAUCHE = [468, 469, 470, 471, 472]
IRIS_DROIT = [473, 474, 475, 476, 477]


def lister_ecrans():
    """Liste des ecrans (x, y, largeur, hauteur), ecran principal en premier."""
    try:
        import ctypes
        from ctypes import wintypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Windows uniquement
        except Exception:
            pass
        ecrans = []

        class MI(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

        PROTO = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                                   ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

        def cb(h, _dc, _r, _l):
            m = MI()
            m.cbSize = ctypes.sizeof(MI)
            ctypes.windll.user32.GetMonitorInfoW(h, ctypes.byref(m))
            r = m.rcMonitor
            ecrans.append((r.left, r.top, r.right - r.left, r.bottom - r.top, bool(m.dwFlags & 1)))
            return 1

        ctypes.windll.user32.EnumDisplayMonitors(0, 0, PROTO(cb), 0)
        ecrans.sort(key=lambda e: (not e[4], e[0], e[1]))
        return [e[:4] for e in ecrans] or [(0, 0, 1920, 1080)]
    except Exception:
        return [(0, 0, 1920, 1080)]


def ecran_de(ecrans, x, y):
    for e in ecrans:
        if e[0] <= x < e[0] + e[2] and e[1] <= y < e[1] + e[3]:
            return e
    return ecrans[0]


def lister_memes():
    vids = [p for p in DOSSIER_MEMES.glob("*") if p.suffix.lower() in EXTENSIONS]
    vids.sort(key=lambda p: (len(p.stem), p.stem.lower()))
    if not vids:
        raise SystemExit("Aucune video dans " + str(DOSSIER_MEMES)
                         + "\nMets-y tes memes (1.mp4, 2.mp4...) puis relance.")
    return vids


def verifier_modele():
    """Telecharge le modele officiel MediaPipe (~3,7 Mo) au premier lancement."""
    if MODELE.exists():
        return
    print("Premier lancement : telechargement du modele de detection du visage...")
    tmp = MODELE.with_suffix(".part")
    urllib.request.urlretrieve(URL_MODELE, tmp)
    tmp.replace(MODELE)
    print("Modele OK.")


def ouvrir_webcam(index=None):
    """Ouvre la webcam demandee, sinon la meilleure trouvee automatiquement.
    Priorite : une vraie camera (image qui bouge) > une image non noire > n'importe laquelle.
    Les cameras virtuelles qui affichent une image fixe passent donc apres la vraie webcam."""
    backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
    candidats = []
    for i in ([index] if index is not None else range(5)):
        cap = cv2.VideoCapture(i, backend)
        if not cap.isOpened():
            cap.release()
            continue
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        moyennes, vivante, prec = [], False, None
        for _ in range(15):
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            petit = cv2.resize(frame, (64, 36)).astype(np.float32)
            moyennes.append(float(petit.mean()))
            if prec is not None and float(np.abs(petit - prec).mean()) > 0.3:
                vivante = True
            prec = petit
        if not moyennes:
            cap.release()
            continue
        note = 2 if vivante else (1 if max(moyennes) > 2 else 0)
        if index is not None or note == 2:
            print(f"Webcam {i} utilisee (--camera N pour en choisir une autre)")
            for _, _, c in candidats:
                c.release()
            return cap
        candidats.append((note, i, cap))
    if not candidats:
        raise SystemExit("Webcam introuvable : branche-la, ferme les applis qui l'utilisent, ou essaie --camera 1")
    candidats.sort(key=lambda c: (-c[0], c[1]))
    note, i, cap = candidats[0]
    for _, _, c in candidats[1:]:
        c.release()
    print(f"Webcam {i} utilisee (image {'fixe' if note == 1 else 'noire'} : "
          "verifie qu'aucune autre appli ne l'utilise, ou essaie --camera N)")
    return cap


def pitch_deg(matrice):
    """Inclinaison de la tete : positif = tete baissee."""
    r = np.array(matrice)[:3, :3]
    return -math.degrees(math.asin(max(-1.0, min(1.0, r[1, 2]))))


class LecteurMeme:
    def __init__(self, memes, hasard):
        self.memes = memes
        self.hasard = hasard
        self.idx = 0
        self.proc = None
        self.ffplay = shutil.which("ffplay")
        if not self.ffplay:
            raise SystemExit("ffplay introuvable : installe FFmpeg (voir README).")
        if hasard:
            random.shuffle(self.memes)

    def en_cours(self):
        return self.proc is not None and self.proc.poll() is None

    def jouer(self, ecran):
        if self.en_cours():
            return None
        video = self.memes[self.idx]
        self.idx += 1
        if self.idx >= len(self.memes):
            self.idx = 0
            if self.hasard:
                random.shuffle(self.memes)
        ex, ey, ew, eh = ecran
        w = int(ew * 0.45)
        h = int(w * 9 / 16)
        x = ex + int(ew * 0.03)
        y = ey + int((eh - h) * 0.55)
        self.proc = subprocess.Popen(
            [self.ffplay, "-hide_banner", "-loglevel", "quiet",
             "-autoexit", "-alwaysontop", "-noborder",
             "-window_title", "MEME",
             "-x", str(w), "-y", str(h), "-left", str(x), "-top", str(y),
             str(video)],
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return video.name

    def stop(self):
        if self.en_cours():
            self.proc.terminate()


def dessiner_yeux(img, pts, couleur):
    h, w = img.shape[:2]
    for iris in (IRIS_GAUCHE, IRIS_DROIT):
        cx, cy = pts[iris[0]].x * w, pts[iris[0]].y * h
        bx = pts[iris[1]].x * w
        r = max(3, int(abs(bx - cx) * 1.1))
        c = (int(cx), int(cy))
        # halo + iris plein, comme dans la video de reference
        overlay = img.copy()
        cv2.circle(overlay, c, r * 3, couleur, -1, cv2.LINE_AA)
        cv2.addWeighted(overlay, 0.25, img, 0.75, 0, img)
        cv2.circle(img, c, r, couleur, -1, cv2.LINE_AA)
        cv2.circle(img, c, max(1, r // 3), (255, 255, 255), -1, cv2.LINE_AA)


def bandeau(img, texte, couleur):
    h, w = img.shape[:2]
    cv2.rectangle(img, (0, 0), (w, 46), (0, 0, 0), -1)
    cv2.circle(img, (24, 23), 10, couleur, -1, cv2.LINE_AA)
    cv2.putText(img, texte, (44, 33), cv2.FONT_HERSHEY_DUPLEX, 0.9, couleur, 2, cv2.LINE_AA)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hasard", action="store_true")
    ap.add_argument("--enchaine", action="store_true")
    ap.add_argument("--camera", type=int, default=None)
    ap.add_argument("--ecran", type=int, default=0)
    args = ap.parse_args()

    verifier_modele()

    memes = lister_memes()
    print("Memes :", ", ".join(m.name for m in memes))

    cap = ouvrir_webcam(args.camera)

    detecteur = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODELE)),
        running_mode=vision.RunningMode.VIDEO,
        num_faces=1,
        output_face_blendshapes=True,
        output_facial_transformation_matrixes=True,
    ))

    # Fenetre webcam a droite, meme a gauche qui la chevauche (comme le TikTok)
    FEN = "MEME FOCUS"
    cv2.namedWindow(FEN, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(FEN, 960, 540)
    ecrans = lister_ecrans()
    num = args.ecran if args.ecran else (2 if len(ecrans) > 1 else 1)
    ex, ey, ew, eh = ecrans[min(num, len(ecrans)) - 1]
    print(f"{len(ecrans)} ecran(s) ; fenetre webcam sur l'ecran {min(num, len(ecrans))}")
    cv2.moveWindow(FEN, ex + ew - 960 - int(ew * 0.04), ey + int((eh - 540) * 0.4))
    lecteur = LecteurMeme(memes, args.hasard)

    def ecran_webcam():
        try:
            wx, wy, ww, wh = cv2.getWindowImageRect(FEN)
            return ecran_de(ecrans, wx + ww // 2, wy + wh // 2)
        except Exception:
            return ecrans[min(num, len(ecrans)) - 1]

    seuil = 0.35          # score au-dela duquel on considere que tu regardes en bas
    duree_mini = 0.45     # secondes de regard bas avant de declencher (evite les clignements)
    MARGE_CLAVIER_YEUX = 0.05
    MARGE_CLAVIER_TETE = 3.0
    DELTA_MIN_YEUX = 0.05
    DELTA_MIN_TETE = 2.0
    base_yeux, base_pitch, base_haut = None, None, 0.0
    base_yeux_clavier, base_pitch_clavier = None, None
    dernier_tete = 0.0
    calib = deque(maxlen=45)
    calib_auto = True
    debug = False
    bas_depuis = None
    arme = True
    lisse = 0.0
    dernier_meme = ""
    t0 = time.monotonic()

    while True:
        ok, frame = cap.read()
        if not ok:
            continue
        frame = cv2.flip(frame, 1)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        ts = int((time.monotonic() - t0) * 1000)
        res = detecteur.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)

        regarde_bas = False
        score = 0.0
        if res.face_landmarks:
            pts = res.face_landmarks[0]
            bs = {c.category_name: c.score for c in res.face_blendshapes[0]}
            yeux = (bs.get("eyeLookDownLeft", 0) + bs.get("eyeLookDownRight", 0)) / 2
            haut = (bs.get("eyeLookUpLeft", 0) + bs.get("eyeLookUpRight", 0)) / 2
            pitch = pitch_deg(res.facial_transformation_matrixes[0].data
                              if hasattr(res.facial_transformation_matrixes[0], "data")
                              else res.facial_transformation_matrixes[0])

            if calib_auto:
                calib.append((yeux, pitch, haut))
                if len(calib) == calib.maxlen:
                    base_yeux = float(np.median([c[0] for c in calib]))
                    base_pitch = float(np.median([c[1] for c in calib]))
                    base_haut = float(np.median([c[2] for c in calib]))
                    calib_auto = False
                    print(f"Calibre : yeux={base_yeux:.2f} tete={base_pitch:.1f} deg")

            if base_yeux is not None:
                d_yeux = yeux - base_yeux      # > 0 : les yeux descendent
                d_tete = pitch - base_pitch    # > 0 : la tete se baisse
                d_haut = haut - base_haut      # > 0 : les yeux montent
                if base_yeux_clavier is not None:
                    d_yeux -= max(0.0, base_yeux_clavier - base_yeux) + MARGE_CLAVIER_YEUX
                    d_tete -= max(0.0, base_pitch_clavier - base_pitch) + MARGE_CLAVIER_TETE
                if d_haut > 0.12 or d_tete < -4 or d_yeux < -0.05:
                    # tu regardes en haut / tete relevee : jamais de meme
                    score = 0.0
                elif base_yeux_clavier is not None and (
                    d_yeux < DELTA_MIN_YEUX or d_tete < DELTA_MIN_TETE
                ):
                    score = 0.0
                else:
                    # il faut que les yeux descendent vraiment ; la tete baissee renforce
                    score = max(0.0, d_yeux) * 1.6 + max(0.0, d_tete) / 20.0
                    if d_yeux < 0.08 and d_tete < 12:
                        score *= 0.4
                lisse = lisse * 0.6 + score * 0.4
                regarde_bas = lisse > seuil
                dernier_tete = d_tete
        else:
            # visage perdu : ca compte comme "telephone" seulement si la tete etait en train de baisser
            pts = None
            if base_yeux is not None and (dernier_tete > 8 or lisse > seuil * 0.6):
                lisse = lisse * 0.6 + 1.0 * 0.4
            else:
                lisse *= 0.6
            regarde_bas = base_yeux is not None and lisse > seuil

        now = time.monotonic()
        if regarde_bas:
            bas_depuis = bas_depuis or now
            if (now - bas_depuis) >= duree_mini and (arme or args.enchaine) and not lecteur.en_cours():
                nom = lecteur.jouer(ecran_webcam())
                if nom:
                    dernier_meme = nom
                    arme = False
                    print("MEME !", nom)
        else:
            bas_depuis = None
            if not lecteur.en_cours():
                arme = True

        couleur = ROUGE if (regarde_bas or lecteur.en_cours()) else VERT
        if pts is not None:
            dessiner_yeux(frame, pts, couleur)
        if base_yeux is None:
            bandeau(frame, "CALIBRATION... regarde ton ecran", (255, 255, 255))
        elif couleur == ROUGE:
            bandeau(frame, "TELEPHONE DETECTE", ROUGE)
        else:
            bandeau(frame, "AU TRAVAIL", VERT)

        if debug:
            h = frame.shape[0]
            txt = f"score {lisse:.2f} / seuil {seuil:.2f}   dernier: {dernier_meme}"
            if res.face_landmarks and base_yeux is not None:
                txt += f"   yeux bas {yeux:.2f} (base {base_yeux:.2f})  yeux haut {haut:.2f}  tete {pitch:.1f} (base {base_pitch:.1f})"
                if base_yeux_clavier is not None:
                    txt += f"  clavier {base_yeux_clavier:.2f}/{base_pitch_clavier:.1f}"
            cv2.putText(frame, txt, (12, h - 16), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)

        cv2.imshow(FEN, frame)
        k = cv2.waitKey(1) & 0xFF
        if k in (ord("q"), 27):
            break
        elif k == ord("c"):
            calib.clear()
            calib_auto = True
            base_yeux = None
            base_yeux_clavier = None
            base_pitch_clavier = None
            print("Recalibration...")
        elif k == ord("k"):
            if base_yeux is None:
                print("Attends la fin de la calibration de l'ecran avant de calibrer le clavier.")
            elif res.face_landmarks:
                base_yeux_clavier = yeux
                base_pitch_clavier = pitch
                print(f"Position clavier calibree : yeux={yeux:.2f} tete={pitch:.1f} deg")
            else:
                print("Visage non detecte : impossible de calibrer le clavier.")
        elif k in (ord("+"), ord("=")):
            seuil = max(0.08, seuil - 0.05)
            print(f"Plus sensible : seuil {seuil:.2f}")
        elif k in (ord("-"), ord("_")):
            seuil = min(1.5, seuil + 0.05)
            print(f"Moins sensible : seuil {seuil:.2f}")
        elif k == ord("m"):
            nom = lecteur.jouer(ecran_webcam())
            if nom:
                dernier_meme = nom
        elif k == ord("d"):
            debug = not debug
        if cv2.getWindowProperty(FEN, cv2.WND_PROP_VISIBLE) < 1:
            break

    lecteur.stop()
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
