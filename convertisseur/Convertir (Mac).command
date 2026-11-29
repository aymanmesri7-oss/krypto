#!/bin/bash
# Convertit HEIC -> JPG et MOV -> MP4 dans une copie "NOM_converti" du dossier. L'original n'est jamais touche.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

# --- 1. Outils (installes automatiquement la premiere fois) ---
if ! command -v ffmpeg >/dev/null || ! { command -v magick || command -v convert; } >/dev/null; then
  echo "Premiere utilisation : installation des outils (quelques minutes, ton mot de passe Mac peut etre demande)..."
  if ! command -v brew >/dev/null; then
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" || { echo "Echec installation."; read -r -p "Entree pour fermer"; exit 1; }
    export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
  fi
  brew install ffmpeg imagemagick || { echo "Echec installation."; read -r -p "Entree pour fermer"; exit 1; }
fi
IM=$(command -v magick || command -v convert)

# --- 2. Dossier a convertir ---
SRC="$1"
if [ -z "$SRC" ]; then
  echo; echo "Glisse ton dossier dans cette fenetre puis appuie sur Entree :"
  read -r SRC
  SRC="${SRC%"${SRC##*[! ]}"}"   # espaces de fin
  SRC="${SRC//\\/}"              # antislashs ajoutes par le glisser-deposer
  SRC="${SRC#\'}"; SRC="${SRC%\'}"; SRC="${SRC#\"}"; SRC="${SRC%\"}"
fi
SRC="${SRC%/}"
[ -d "$SRC" ] || { echo "Dossier introuvable : $SRC"; read -r -p "Entree pour fermer"; exit 1; }
DST="${SRC}_converti"
mkdir -p "$DST"
ERR="$DST/erreurs.txt"; : > "$ERR"

# --- 3. Conversion ---
TOTAL=$(find "$SRC" -type f | wc -l | tr -d ' ')
N=0
while IFS= read -r -d '' f <&3; do
  N=$((N+1))
  rel="${f#"$SRC"/}"
  ext=$(echo "${f##*.}" | tr '[:upper:]' '[:lower:]')
  case "$ext" in heic|heif) out="${rel%.*}.jpg" ;; mov) out="${rel%.*}.mp4" ;; *) out="$rel" ;; esac
  out="$DST/$out"
  echo "Fichier $N/$TOTAL : $rel"
  [ -e "$out" ] && continue   # deja fait (permet de relancer apres une coupure)
  mkdir -p "$(dirname "$out")"
  tmp="$out.part"
  case "$ext" in
    heic|heif) "$IM" "$f" -auto-orient -quality 95 "jpg:$tmp" </dev/null 2>>"$ERR.log" ;;
    mov) ffmpeg -nostdin -loglevel error -y -i "$f" -map 0:v:0 -map 0:a? -map_metadata 0 \
           -c:v libx264 -crf 18 -preset medium -pix_fmt yuv420p -c:a aac -b:a 192k \
           -movflags +faststart -f mp4 "$tmp" 2>>"$ERR.log" ;;
    *) cp -p "$f" "$tmp" ;;
  esac
  if [ $? -eq 0 ] && [ -s "$tmp" ]; then
    mv "$tmp" "$out"; touch -r "$f" "$out"
  else
    rm -f "$tmp"; echo "$rel" >> "$ERR"; echo "   -> ERREUR, on passe au suivant"
  fi
done 3< <(find "$SRC" -type f -print0)
rm -f "$ERR.log"

# --- 4. Bilan ---
echo
if [ -s "$ERR" ]; then
  echo "Termine, mais $(wc -l < "$ERR" | tr -d ' ') fichier(s) en erreur (liste dans erreurs.txt) :"; cat "$ERR"
else
  rm -f "$ERR"; echo "Termine sans erreur ! Resultat : $DST"
fi
open "$DST" 2>/dev/null
read -r -p "Entree pour fermer"
