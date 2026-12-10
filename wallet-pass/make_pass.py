#!/usr/bin/env python3
"""Génère une carte Apple Wallet (.pkpass) avec ton propre design.

Exemple :
  python3 make_pass.py --name "McDo" --barcode 123456789 --bg "#0b4a1a" --fg "#ffcc00" \
      --cert cert.pem --key key.pem --wwdr wwdr.pem --pass-type pass.com.moi.cartes --team ABCDE12345
"""
import argparse, csv, hashlib, json, os, subprocess, tempfile, uuid, zipfile


def rgb(hex_):
    h = hex_.lstrip("#")
    return "rgb({},{},{})".format(*(int(h[i:i + 2], 16) for i in (0, 2, 4)))


def build(a):
    d = tempfile.mkdtemp()
    pass_json = {
        "formatVersion": 1,
        "passTypeIdentifier": a.pass_type,
        "teamIdentifier": a.team,
        "serialNumber": str(uuid.uuid4()),
        "organizationName": a.name,
        "description": a.name,
        "logoText": a.name,
        "backgroundColor": rgb(a.bg),
        "foregroundColor": rgb(a.fg),
        "labelColor": rgb(a.fg),
        "storeCard": {"primaryFields": [{"key": "label", "label": a.label, "value": a.value}]},
        "barcodes": [{"format": a.format, "message": a.barcode, "messageEncoding": "iso-8859-1"}],
    }
    with open(os.path.join(d, "pass.json"), "w") as f:
        json.dump(pass_json, f, ensure_ascii=False)

    # Images : ton logo si fourni, sinon une pastille de la couleur du texte.
    src = a.logo
    if not src:
        src = os.path.join(d, "_tmp.png")
        subprocess.run(["convert", "-size", "174x174", f"xc:{a.bg}", "-fill", a.fg,
                        "-draw", "circle 87,87 87,20", src], check=True)
    for name, size in [("icon", 29), ("icon@2x", 58), ("logo", 50), ("logo@2x", 100)]:
        subprocess.run(["convert", src, "-resize", f"{size}x{size}", os.path.join(d, name + ".png")], check=True)
    if a.strip:  # image de fond de la carte
        for name, w in [("strip", 375), ("strip@2x", 750)]:
            subprocess.run(["convert", a.strip, "-resize", f"{w}x{w * 123 // 375}^", "-gravity", "center",
                            "-extent", f"{w}x{w * 123 // 375}", os.path.join(d, name + ".png")], check=True)
    if os.path.exists(os.path.join(d, "_tmp.png")):
        os.remove(os.path.join(d, "_tmp.png"))

    files = sorted(os.listdir(d))
    manifest = {f: hashlib.sha1(open(os.path.join(d, f), "rb").read()).hexdigest() for f in files}
    with open(os.path.join(d, "manifest.json"), "w") as f:
        json.dump(manifest, f)

    cmd = ["openssl", "smime", "-binary", "-sign", "-certfile", a.wwdr, "-signer", a.cert, "-inkey", a.key,
           "-in", os.path.join(d, "manifest.json"), "-out", os.path.join(d, "signature"), "-outform", "DER"]
    if a.key_pass:
        cmd += ["-passin", "pass:" + a.key_pass]
    subprocess.run(cmd, check=True)

    with zipfile.ZipFile(a.out, "w") as z:
        for f in files + ["manifest.json", "signature"]:
            z.write(os.path.join(d, f), f)
    print("OK ->", a.out)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--csv", help="fichier CSV : une ligne par carte (colonnes = options ci-dessous, sans --)")
    p.add_argument("--name")
    p.add_argument("--barcode", help="numéro / contenu du code-barres de ta carte")
    p.add_argument("--format", default="PKBarcodeFormatQR",
                   choices=["PKBarcodeFormatQR", "PKBarcodeFormatCode128", "PKBarcodeFormatPDF417", "PKBarcodeFormatAztec"])
    p.add_argument("--bg", default="#111111")
    p.add_argument("--fg", default="#ffffff")
    p.add_argument("--label", default="Carte")
    p.add_argument("--value", default="")
    p.add_argument("--logo", help="image PNG/JPG pour le logo")
    p.add_argument("--strip", help="image de fond affichée sur la carte")
    p.add_argument("--cert", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--key-pass")
    p.add_argument("--wwdr", required=True, help="certificat Apple WWDR (G4) en PEM")
    p.add_argument("--pass-type", required=True)
    p.add_argument("--team", required=True)
    p.add_argument("--out", default="carte.pkpass")
    a = p.parse_args()
    if not a.csv:
        if not (a.name and a.barcode):
            p.error("--name et --barcode requis (ou --csv)")
        build(a)
    else:
        for row in csv.DictReader(open(a.csv, encoding="utf-8")):
            r = argparse.Namespace(**vars(a))
            for k, v in row.items():
                if v:
                    setattr(r, k.strip(), v.strip())
            if not getattr(r, "out", None) or r.out == "carte.pkpass":
                r.out = r.name.replace(" ", "_") + ".pkpass"
            build(r)
