#!/bin/sh
# Téléverse les morceaux d'image et SHA256SUMS produits par publier.sh vers une release GitHub EXISTANTE, avec curl
# seulement (pour une machine sans `gh`, par exemple celle qui a construit l'image). Le jeton est lu sur l'entrée standard.
# Usage : gh auth token | televerser_release.sh <dépôt> <tag> <dossier des morceaux>
set -eu
DEPOT=$1; TAG=$2; DIR=$3
read -r T
api="https://api.github.com/repos/$DEPOT/releases/tags/$TAG"
id=$(curl -fsSL -H "Authorization: Bearer $T" "$api" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])') \
  || { echo "release $TAG introuvable sur $DEPOT (la créer d'abord : gh release create $TAG --prerelease …)" >&2; exit 1; }
deja=$(curl -fsSL -H "Authorization: Bearer $T" "$api" | python3 -c 'import json,sys; print(" ".join(a["name"] for a in json.load(sys.stdin)["assets"]))')
for f in "$DIR"/SHA256SUMS "$DIR"/tronconneur-*.tar.gz.part*; do
  nom=$(basename "$f")
  case " $deja " in *" $nom "*) echo "$nom : déjà présent, passé"; continue ;; esac
  printf '%s (%s)… ' "$nom" "$(du -h "$f" | cut -f1)"
  # -T diffuse le fichier (--data-binary le chargerait entièrement en mémoire : « out of memory » à 1,9 Go)
  curl -fsSL -X POST -T "$f" -H "Authorization: Bearer $T" -H "Content-Type: application/octet-stream" \
    "https://uploads.github.com/repos/$DEPOT/releases/$id/assets?name=$nom" \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["state"], d["size"], "octets")'
done
echo "actifs de la release $TAG :"
curl -fsSL -H "Authorization: Bearer $T" "$api" | python3 -c 'import json,sys; [print(" ", a["name"], a["size"]) for a in json.load(sys.stdin)["assets"]]'
