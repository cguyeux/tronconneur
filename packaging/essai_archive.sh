#!/bin/sh
# Essai d'une archive du tronçonneur sur une machine Linux, sans aucun réseau (espace de noms réseau vide, `unshare -rn`).
# Usage : essai_archive.sh <archive.zip> <dossier d'essai neuf> <répertoire de 2 appels>
set -eu
ARCH=$(readlink -f "$1"); DEST=$2; SRC=$(readlink -f "$3")
[ -e "$DEST" ] && { echo "le dossier d'essai existe déjà : $DEST"; exit 2; }
mkdir -p "$DEST"; DEST=$(readlink -f "$DEST"); cd "$DEST"
echo "== 1. extraction par unzip"
unzip -q "$ARCH"
R=$(ls -d tronconneur-*/ | head -1); R=${R%/}; cd "$R"
[ -x lancer.sh ] && [ -x python/bin/python3 ] && echo "droits d'exécution conservés"
du -sh . | sed 's/^/taille décompressée : /'
echo "== 2. réseau dans l'espace de noms d'essai"
unshare -rn sh -c 'ip -o link; (curl -sS -m 5 -o /dev/null https://huggingface.co && echo "RÉSEAU JOIGNABLE") || echo "réseau injoignable, comme voulu"'
echo "== 3. catalogue hors réseau"
unshare -rn ./lancer.sh modeles
echo "== 4. passe complète hors réseau (Whisper small, faisceau 1, GLiNER fp16, 4 fils)"
debut=$(date +%s)
unshare -rn ./lancer.sh run --source "$SRC" --cible "$DEST/cible" --lid lid-whisper-small --asr asr-whisper-small \
  --identifiants id-gliner --beam-size 1 --threads 4
echo "durée : $(( $(date +%s) - debut )) s"
echo "== 5. serveur hors réseau (boucle locale seule)"
unshare -rn sh -c '
  ip link set lo up
  ./lancer.sh serveur --sans-navigateur --port 8765 > "$0/serveur.log" 2>&1 &
  pid=$!
  for i in $(seq 1 30); do grep -q "?t=" "$0/serveur.log" 2>/dev/null && break; sleep 1; done
  url=$(grep -o "http://127.0.0.1:8765/[^ ]*" "$0/serveur.log" | head -1); t=${url##*t=}
  echo "page de lancement : $(curl -s -o /dev/null -w %{http_code} http://127.0.0.1:8765/lancement.html)"
  echo "page de validation : $(curl -s -o /dev/null -w %{http_code} http://127.0.0.1:8765/validation.html)"
  echo "sans jeton : $(curl -s -o /dev/null -w %{http_code} http://127.0.0.1:8765/api/catalogue)"
  curl -s "http://127.0.0.1:8765/api/catalogue?t=$t" > "$0/catalogue.json"
  curl -s "http://127.0.0.1:8765/api/troncons?t=$t&cible=$0/cible" > "$0/troncons.json"
  # nom de fichier encodé comme le fait la page (encodeURIComponent) : « tronçon » n est pas ASCII
  f=$(python3 -c "import json,sys,urllib.parse; d=json.load(open(sys.argv[1])); print(urllib.parse.quote(next(x[\"fichier\"] for x in d[\"troncons\"] if x[\"statut\"]==\"anonymise\")))" "$0/troncons.json")
  echo "audio (plage 0-99) : $(curl -s -o /dev/null -w %{http_code} -H "Range: bytes=0-99" "http://127.0.0.1:8765/audio?t=$t&cible=$0/cible&f=$f") pour $f"
  kill $pid
' "$DEST"
python3 - "$DEST" <<'EOF'
import json, sys
d = sys.argv[1]
cat = json.load(open(f"{d}/catalogue.json"))
print("catalogue servi :", ", ".join(sorted(k for k in cat)) if isinstance(cat, dict) else type(cat))
t = json.load(open(f"{d}/troncons.json"))["troncons"]
print(f"tronçons servis : {len(t)}, anonymisés : {sum(x['statut'] == 'anonymise' for x in t)}")
EOF
echo "== essai terminé"
