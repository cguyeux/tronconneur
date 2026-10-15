#!/bin/sh
# Construit l'image à partir d'un contexte tenu sur une machine distante (mp), sans l'écrire sur le poste local.
# Usage : construire.sh <hôte ssh> <répertoire du contexte distant> <étiquette de l'image>
set -eu
HOTE=$1; CTX=$2; IMAGE=$3
ssh "$HOTE" "tar cf - -C '$CTX' ." | docker build -t "$IMAGE" -
