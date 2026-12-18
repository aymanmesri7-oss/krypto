# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow", "pillow-heif", "opencv-python<5", "numpy"]
# ///
"""Prepare les photos de 'entree' pour un slide TikTok (9:16) et les met dans 'sortie'."""
import functools, io, platform, re, subprocess, sys, tempfile, urllib.request, zipfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageEnhance, ImageFilter, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()
ICI = Path(__file__).resolve().parent
ENTREE, SORTIE, OUTILS = ICI / "entree", ICI / "sortie", ICI / ".outils"
TAILLES = {"1080x1920": (1080, 1920), "2160x3840": (2160, 3840)}
EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}
ESRGAN = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-{}.zip"


def reglages():
    r = {"filtre": "aucun", "effacer": "non"}
    f = ICI / "reglages.txt"
    if f.exists():
        for ligne in f.read_text(encoding="utf-8").splitlines():
            if "=" in ligne and not ligne.lstrip().startswith("#"):
                k, v = ligne.split("=", 1)
                r[k.strip().lower()] = v.strip().lower()
    return r


def ouvrir(p):
    img = ImageOps.exif_transpose(Image.open(p))  # rotation iPhone
    icc = img.info.get("icc_profile")
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        fond = Image.new("RGB", img.size, "white")
        fond.paste(img, mask=img.getchannel("A"))
        img = fond
    img = img.convert("RGB")
    if icc:  # Display P3 de l'iPhone -> sRGB, sinon couleurs ternes/fausses
        try:
            img = ImageCms.profileToProfile(img, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                            ImageCms.createProfile("sRGB"), outputMode="RGB")
        except Exception:
            pass
    return img


def sans_bandes(img):
    """Enleve les fines bandes noires deja presentes (captures d'ecran, exports Instagram)."""
    g = np.asarray(img.convert("L"))
    def bande(lignes):  # nb de lignes d'un noir pur au bord, 0 si c'est trop large (= vraie photo sombre)
        n = 0
        for l in lignes:
            if l.mean() >= 3 or l.max() >= 20:
                break
            n += 1
        return n if n <= 0.06 * len(lignes) else 0
    h, b, gch, d = bande(g), bande(g[::-1]), bande(g.T), bande(g.T[::-1])
    return img.crop((gch, h, img.width - d, img.height - b))


def sujet(img):
    """Boite (x0,y0,x1,y1) autour des visages, sinon du corps, sinon None."""
    rgb = np.array(img)
    s = min(1.0, 1000 / max(rgb.shape[:2]))
    petit = cv2.resize(rgb, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    gris = cv2.equalizeHist(cv2.cvtColor(petit, cv2.COLOR_RGB2GRAY))
    m = max(20, int(min(gris.shape) * 0.05))
    casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    boites = list(casc.detectMultiScale(gris, 1.1, 6, minSize=(m, m)))
    visage = bool(boites)
    if boites:  # garde les vrais visages (taille proche du plus grand), ignore les faux petits
        grand = max(b[2] for b in boites)
        boites = [b for b in boites if b[2] >= grand * 0.5]
    else:
        hog = cv2.HOGDescriptor()
        hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
        trouves, poids = hog.detectMultiScale(petit, winStride=(8, 8))
        boites = [b for b, p in zip(trouves, np.ravel(poids)) if p > 0.5]
    if not boites:
        return None, None
    b = np.array(boites)
    boite = (b[:, 0].min() / s, b[:, 1].min() / s, (b[:, 0] + b[:, 2]).max() / s, (b[:, 1] + b[:, 3]).max() / s)
    return boite, ("visage" if visage else "corps")


def cadre(w, h, boite, genre):
    """Rectangle 9:16 le plus grand possible DANS la photo (donc jamais de bande noire)."""
    if w / h > 9 / 16:
        cw, ch = round(h * 9 / 16), h
    else:
        cw, ch = w, round(w * 16 / 9)
    if boite is None:
        cx, cy = w / 2, h / 2
    else:
        x0, y0, x1, y1 = boite
        cx = (x0 + x1) / 2
        cy = (y0 + y1) / 2 + (0.12 * ch if genre == "visage" else 0)  # visage a ~38% du haut
        cy = min(cy, y0 - 0.05 * ch + ch / 2)  # jamais le haut de la tete coupe
    left = int(min(max(cx - cw / 2, 0), w - cw))
    top = int(min(max(cy - ch / 2, 0), h - ch))
    return left, top, left + cw, top + ch


@functools.cache
def realesrgan():
    nom = {"Windows": "windows", "Darwin": "macos"}.get(platform.system(), "ubuntu")
    exe = OUTILS / ("realesrgan-ncnn-vulkan" + (".exe" if nom == "windows" else ""))
    if not exe.exists():
        print("  Telechargement de l'IA d'agrandissement (une seule fois, ~50 Mo)...")
        try:
            OUTILS.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory() as d:
                z = Path(d) / "esrgan.zip"
                urllib.request.urlretrieve(ESRGAN.format(nom), z)
                zipfile.ZipFile(z).extractall(OUTILS)
            exe.chmod(0o755)
        except Exception as e:
            print(f"  (IA indisponible : {e} -> agrandissement classique)")
            return None
    return exe


def agrandir_ia(img):
    exe = realesrgan()
    if exe:
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a.png", Path(d) / "b.png"
            img.save(a)
            r = subprocess.run([str(exe), "-i", str(a), "-o", str(b), "-n", "realesrgan-x4plus",
                                "-m", str(exe.parent / "models")], capture_output=True)
            if r.returncode == 0 and b.exists():
                return Image.open(b).convert("RGB"), True
    return img, False


def effacer(img, titre):
    """L'utilisateur entoure les zones (texte, sticker) ; on les rebouche."""
    bgr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    s = min(1.0, 850 / bgr.shape[0], 1400 / bgr.shape[1])
    fen = f"{titre} - entoure, Entree pour valider chaque zone, Echap quand fini"
    zones = cv2.selectROIs(fen, cv2.resize(bgr, None, fx=s, fy=s), showCrosshair=False)
    cv2.destroyAllWindows(); cv2.waitKey(1)
    if len(zones) == 0:
        return img, 0
    masque = np.zeros(bgr.shape[:2], np.uint8)
    for x, y, w, h in zones:
        masque[int(y / s):int((y + h) / s) + 1, int(x / s):int((x + w) / s) + 1] = 255
    masque = cv2.dilate(masque, np.ones((9, 9), np.uint8))
    # ponytail: inpainting OpenCV (Telea), parfait pour texte/petits stickers ; grosses zones -> passer a LaMa
    bgr = cv2.inpaint(bgr, masque, 7, cv2.INPAINT_TELEA)
    return Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)), len(zones)


def filtre(img, nom):
    if nom in ("noir_blanc", "noir et blanc", "nb"):
        # style "ski" : noirs profonds, blancs lumineux, gros contraste
        g = ImageOps.autocontrast(ImageOps.grayscale(img), cutoff=0.2)
        g = ImageEnhance.Contrast(g).enhance(1.12)
        return ImageEnhance.Sharpness(g).enhance(1.3).convert("RGB")
    if nom in ("sombre_chaud", "sombre et chaud"):
        img = ImageEnhance.Brightness(img).enhance(0.88)
        img = ImageEnhance.Contrast(img).enhance(1.08)
        r, g, b = img.split()
        return Image.merge("RGB", (r.point(lambda v: min(255, v * 1.06)), g, b.point(lambda v: v * 0.9)))
    return img


def ordre(p):  # IMG_2 avant IMG_10
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def main():
    ENTREE.mkdir(exist_ok=True)
    photos = sorted((p for p in ENTREE.iterdir() if p.suffix.lower() in EXTS), key=ordre)
    if not photos:
        print("Aucune photo dans le dossier 'entree'. Mets-y tes photos puis relance.")
        return
    r = reglages()
    for dossier in TAILLES:
        (SORTIE / dossier).mkdir(parents=True, exist_ok=True)
        for vieux in (SORTIE / dossier).glob("*.jpg"):
            vieux.unlink()
    chiffres = max(2, len(str(len(photos))))
    print(f"{len(photos)} photo(s) - filtre : {r['filtre']}\n")
    for i, p in enumerate(photos, 1):
        num = f"{i:0{chiffres}d}"
        try:
            img = ouvrir(p)
        except Exception as e:
            print(f"{num}  {p.name} : illisible ({e}), ignoree")
            continue
        notes = []
        if r["effacer"] in ("oui", "yes", "1"):
            img, n = effacer(img, f"{num} {p.name}")
            if n:
                notes.append(f"{n} zone(s) effacee(s)")
        img = sans_bandes(img)
        boite, genre = sujet(img)
        notes.append(f"{genre} trouve" if genre else "personne -> centre")
        img = img.crop(cadre(*img.size, boite, genre))
        if img.height < 3840 / 1.5:  # trop petite pour une 4K nette
            img, ia = agrandir_ia(img)
            notes.append("agrandie par IA" if ia else "agrandie (classique)")
        img = filtre(img, r["filtre"])
        for dossier, (w, h) in TAILLES.items():
            out = img.resize((w, h), Image.LANCZOS)
            out = out.filter(ImageFilter.UnsharpMask(radius=1 if w == 1080 else 2, percent=50, threshold=2))
            out.save(SORTIE / dossier / f"{num}.jpg", "JPEG", quality=96, subsampling=0, optimize=True)
        print(f"{num}  {p.name}  ({', '.join(notes)})")
    print(f"\nTermine ! Tes photos sont dans : {SORTIE}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\nErreur : {e}")
        sys.exit(1)
