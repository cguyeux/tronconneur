#!/bin/sh
# Tronçonneur d'appels d'urgence (Linux) : double-cliquer, ou lancer depuis un terminal. Aucune installation requise.
ICI="$(cd "$(dirname "$0")" && pwd)"
export PYTHONPATH="$ICI/app:$ICI/lib" PYTHONNOUSERSITE=1 HF_HUB_OFFLINE=1 TRONCONNEUR_RACINE="$ICI"
# bibliothèques CUDA du pack GPU, si présent
for d in "$ICI"/lib/nvidia/*/lib; do [ -d "$d" ] && LD_LIBRARY_PATH="$d${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"; done
export LD_LIBRARY_PATH
exec "$ICI/python/bin/python3" -m tronconneur "$@"
