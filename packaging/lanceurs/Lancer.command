#!/bin/sh
# Tronçonneur d'appels d'urgence (macOS) : double-cliquer dans le Finder. Au premier lancement, si macOS bloque
# l'ouverture : clic droit sur ce fichier, « Ouvrir », puis confirmer (archive non signée).
ICI="$(cd "$(dirname "$0")" && pwd)"
xattr -dr com.apple.quarantine "$ICI" 2>/dev/null
export PYTHONPATH="$ICI/app:$ICI/lib" PYTHONNOUSERSITE=1 HF_HUB_OFFLINE=1 TRONCONNEUR_RACINE="$ICI"
exec "$ICI/python/bin/python3" -m tronconneur "$@"
