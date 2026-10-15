#!/bin/sh
# Enregistre une image en archive compressée découpée en morceaux de moins de 2 Go (limite d'un actif de release GitHub),
# avec le fichier SHA256SUMS que lit install.sh. Usage : publier.sh <image:tag> <version> <dossier de sortie>
set -eu
IMG=$1; VERSION=$2; OUT=$3
mkdir -p "$OUT"; cd "$OUT"
docker save "$IMG" | gzip -1 | split -b 1900M - "tronconneur-$VERSION.tar.gz.part"
sha256sum tronconneur-"$VERSION".tar.gz.part* > SHA256SUMS
ls -l; cat SHA256SUMS
