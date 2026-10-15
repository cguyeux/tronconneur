#!/bin/sh
# Essai du pack GPU sur une machine Linux à carte NVIDIA, sans aucun réseau (espace de noms réseau vide, `unshare -rn`).
# Usage : essai_archive_gpu.sh <archive.zip> <pack-gpu.zip> <dossier d'essai neuf> <répertoire de 2 appels> [<LID> <ASR>]
# Complète `essai_archive.sh` (mode portable) : même archive, pack GPU décompressé PAR-DESSUS, passe en mode GPU.
set -eu
ARCH=$(readlink -f "$1"); PACK=$(readlink -f "$2"); DEST=$3; SRC=$(readlink -f "$4")
LID=${5:-lid-whisper-turbo-gpu}; ASR=${6:-asr-whisper-turbo-gpu}
[ -e "$DEST" ] && { echo "le dossier d'essai existe déjà : $DEST"; exit 2; }
mkdir -p "$DEST"; DEST=$(readlink -f "$DEST"); cd "$DEST"
echo "== 0. carte visible"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
echo "== 1. extraction de l'archive puis du pack GPU par-dessus"
unzip -q "$ARCH"
R=$(ls -d tronconneur-*/ | head -1); R=${R%/}
unzip -q -o "$PACK"
cd "$R"
[ -x lancer.sh ] && [ -x python/bin/python3 ] && echo "droits d'exécution conservés"
du -sh . | sed 's/^/taille décompressée : /'
echo "== 2. espaces de noms utilisateur"
if unshare -rn true 2>/dev/null; then ISOL="unshare -rn"; echo "unshare -rn disponible : essai sans réseau"
else ISOL=""; echo "unshare -rn REFUSÉ par ce nœud : essai AVEC réseau (non isolé), modèles pourtant tous locaux"; fi
echo "== 3. catalogue en mode GPU"
$ISOL ./lancer.sh modeles | grep -i -E "mode gpu|gpu" | head -12
echo "== 4. passe complète en mode GPU ($LID / $ASR, faisceau 5, GLiNER fp16)"
debut=$(date +%s)
HF_HUB_OFFLINE=1 $ISOL ./lancer.sh run --source "$SRC" --cible "$DEST/cible" --mode gpu --lid "$LID" --asr "$ASR" \
  --identifiants id-gliner --beam-size 5 --threads "${SLURM_CPUS_PER_TASK:-4}"
echo "durée : $(( $(date +%s) - debut )) s"
nvidia-smi --query-gpu=memory.used --format=csv,noheader | sed 's/^/mémoire GPU après la passe : /'
python3 - "$DEST" <<'EOF'
import json, glob, sys
d = sys.argv[1]
for f in sorted(glob.glob(f"{d}/cible/**/*.json", recursive=True))[:3]:
    print("sortie :", f)
EOF
echo "== essai terminé"
