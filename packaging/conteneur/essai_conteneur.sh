#!/bin/sh
# Essai d'une image SANS RÉSEAU (--network none) : catalogue, passe de 2 appels, serveur à jeton fixe sondé de l'intérieur.
# Usage : essai_conteneur.sh <image> <répertoire de 2 appels> <répertoire de travail neuf>
# À lancer détaché (setsid) si l'appelant peut disparaître : la passe dure quelques minutes.
set -eu
IMG=$1; SRC=$(readlink -f "$2"); W=$3
[ -e "$W" ] && { echo "le dossier de travail existe déjà : $W"; exit 2; }
mkdir -p "$W/source" "$W/cible"; W=$(readlink -f "$W")
for f in "$SRC"/*; do cp -L "$f" "$W/source/"; done
chmod -R a+rwX "$W"            # l'utilisateur du conteneur (uid 10001) doit pouvoir écrire dans cible
echo "== 0. image"
docker image inspect "$IMG" --format 'version {{index .Config.Labels "org.opencontainers.image.version"}}, {{.Size}} octets'
echo "== 1. catalogue hors réseau"
docker run --rm --network none --entrypoint /opt/tronconneur/lancer.sh "$IMG" modeles 2>&1 | grep -v onnxruntime | head -12
echo "== 2. passe de 2 appels hors réseau (mode processeur)"
debut=$(date +%s)
docker run --rm --network none -v "$W:/donnees" --entrypoint /opt/tronconneur/lancer.sh "$IMG" run \
  --source /donnees/source --cible /donnees/cible/essai --lid lid-whisper-small --asr asr-whisper-small \
  --identifiants id-gliner --beam-size 1 --threads 4 2>&1 | grep -v onnxruntime | tail -3
echo "durée : $(( $(date +%s) - debut )) s"
echo "== 3. serveur, jeton fixe, sondé depuis l'intérieur du conteneur (aucun réseau)"
NOM=tronc_essai_$$
docker run -d --rm --name "$NOM" --network none -e TRONCONNEUR_JETON=jeton-essai -v "$W:/donnees" "$IMG" >/dev/null
trap 'docker stop "$NOM" >/dev/null 2>&1 || true' EXIT     # un contrôle qui échoue ne laisse pas le conteneur tourner
trap 'exit 130' INT HUP TERM
for i in $(seq 1 30); do docker logs "$NOM" 2>&1 | grep -q "?t=" && break; sleep 1; done
cat > "$W/sonde.py" <<'PY'
import json, urllib.request, urllib.error, urllib.parse
b = "http://127.0.0.1:8765"
def code(u, h=None):
    try:
        return urllib.request.urlopen(urllib.request.Request(u, headers=h or {})).status
    except urllib.error.HTTPError as e:
        return e.code
print("page de lancement :", code(b + "/lancement.html"))
print("sans jeton :", code(b + "/api/catalogue"))
cat = json.load(urllib.request.urlopen(b + "/api/catalogue?t=jeton-essai"))
print("avec jeton : 200, version", cat["version"], ", dossiers proposés :", cat["dossiers_defaut"])
print("hôte arbitraire + jeton :", code(b + "/api/catalogue?t=jeton-essai", {"Host": "tronconneur.sdis01.local"}))
r = json.load(urllib.request.urlopen(b + "/api/ls?t=jeton-essai"))
print("racines du sélecteur :", [x["chemin"] for x in r["racines"]])
t = json.load(urllib.request.urlopen(b + "/api/troncons?t=jeton-essai&cible=/donnees/cible/essai"))["troncons"]
an = [x for x in t if x["statut"] == "anonymise"]
print("tronçons servis :", len(t), "anonymisés :", len(an))
if not an:
    print("audio plage 0-99 : NON VÉRIFIÉ (aucun tronçon retenu, changer les appels d'essai)")
else:
    f = urllib.parse.quote(an[0]["fichier"])
    req = urllib.request.Request(b + f"/audio?t=jeton-essai&cible=/donnees/cible/essai&f={f}", headers={"Range": "bytes=0-99"})
    print("audio plage 0-99 :", urllib.request.urlopen(req).status)
PY
docker cp "$W/sonde.py" "$NOM:/tmp/sonde.py"
docker exec "$NOM" /opt/tronconneur/python/bin/python3 /tmp/sonde.py
echo "utilisateur dans le conteneur : $(docker exec "$NOM" id -un)"
echo "état de santé : $(docker inspect --format '{{.State.Health.Status}}' "$NOM")"
docker stop "$NOM" >/dev/null
echo "== essai terminé"
