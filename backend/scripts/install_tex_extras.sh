#!/usr/bin/env bash
# Installs the handful of LaTeX packages from texlive-fonts-extra that resume
# templates commonly use (icons + Jake's optional fonts) WITHOUT keeping the
# 1.7 GB texlive-fonts-extra package installed.
#   usage: TEX_EXTRAS="roboto noto fira" install_tex_extras.sh [extra-package ...]
#   (roboto/noto/fira/lato are large: add them only if your template uses them)
set -euo pipefail
PKGS=(fontawesome5 fontawesome academicons sourcesanspro cormorantgaramond opensans sourceserifpro fontaxes mweights ${TEX_EXTRAS:-} "$@")
WORK=$(mktemp -d)
cd "$WORK"
apt-get download texlive-fonts-extra >/dev/null
dpkg-deb -x texlive-fonts-extra_*.deb x
SRC=x/usr/share/texlive/texmf-dist
DEST=${TEXMFLOCAL:-/usr/local/share/texmf}
for p in "${PKGS[@]}"; do
  while IFS= read -r d; do
    rel=${d#"$SRC/"}
    mkdir -p "$DEST/$(dirname "$rel")"
    cp -r "$d" "$DEST/$rel"
  done < <(find "$SRC" -type d -name "$p" 2>/dev/null)
done
mktexlsr "$DEST" >/dev/null 2>&1 || mktexlsr >/dev/null 2>&1
for m in $(find "$DEST/fonts/map" -name '*.map' 2>/dev/null); do
  updmap-sys --enable Map="$(basename "$m")" >/dev/null 2>&1 || true
done
updmap-sys >/dev/null 2>&1 || true
cd /
rm -rf "$WORK"
echo "Installed TeX extras into $DEST"
