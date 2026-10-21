#!/bin/sh
# Tronçonneur d'appels d'urgence : installation clé en main sur un serveur Debian (ou toute machine Linux avec Docker).
#
#   sh install.sh                 télécharge l'image (ou la charge depuis un fichier), prépare les dossiers, démarre, affiche le lien
#   sh install.sh lien            réaffiche le lien à donner aux opérateurs
#   sh install.sh etat            état du conteneur
#   sh install.sh arreter         arrête l'outil (les données restent dans le dossier de données)
#   sh install.sh demarrer        redémarre l'outil
#   sh install.sh maj             télécharge la version indiquée par VERSION et redémarre dessus
#
# Variables (facultatives, à poser avant la commande) :
#   DONNEES=/srv/tronconneur      dossier de données sur le serveur (source/ pour les appels, cible/ pour les résultats)
#   PORT=8765                     port d'écoute sur le serveur
#   ADRESSE=                      adresse du serveur sur laquelle publier le port (vide : toutes les interfaces ;
#                                 192.168.x.y pour le seul réseau local, 127.0.0.1 pour la seule machine)
#   VERSION=0.3.0a6              version de l'image à installer
#   IMAGE_FICHIER=…tar.gz         pour installer depuis un fichier déjà téléchargé au lieu d'Internet
#   DEPOT=cguyeux/tronconneur     dépôt GitHub qui publie les images
#   GITHUB_TOKEN=…                nécessaire seulement si le dépôt est privé
set -eu

DONNEES=${DONNEES:-/srv/tronconneur}
PORT=${PORT:-8765}
ADRESSE=${ADRESSE:-}
VERSION=${VERSION:-0.3.0a6}
DEPOT=${DEPOT:-cguyeux/tronconneur}
IMAGE=tronconneur:$VERSION
NOM=tronconneur
UID_CONTENEUR=10001

dire() { printf '%s\n' "$*"; }
echec() { dire "ERREUR : $*" >&2; exit 1; }

verifier_docker() {
  command -v docker >/dev/null 2>&1 || echec "Docker n'est pas installé. Sur Debian : https://docs.docker.com/engine/install/debian/ (paquets docker-ce), puis relancer."
  docker info >/dev/null 2>&1 || echec "Docker est installé mais inaccessible : lancer ce script avec sudo, ou ajouter l'utilisateur au groupe docker."
}

telecharger() {
  # L'image est publiée en morceaux de moins de 2 Go (limite GitHub) : tronconneur-<version>.tar.gz.partaa, .partab…
  # plus un fichier SHA256SUMS. On télécharge, on vérifie, on recolle.
  # Les morceaux (environ 2,4 Go) sont posés dans le dossier de données et non dans /tmp, souvent petit ou en mémoire.
  mkdir -p "$DONNEES"
  libre=$(df -Pk "$DONNEES" | awk 'NR==2 {print int($4 / 1048576)}')
  [ "${libre:-0}" -ge 3 ] || echec "moins de 3 Go libres dans $DONNEES (${libre:-0} Go) : libérer de la place ou poser DONNEES sur un disque plus grand"
  tmp=$(mktemp -d "$DONNEES/.telechargement.XXXXXX") || echec "impossible de créer un dossier temporaire dans $DONNEES"
  trap 'rm -rf "$tmp"' EXIT
  base="https://github.com/$DEPOT/releases/download/v$VERSION"
  auth=""
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    # dépôt privé : passer par l'API pour chaque actif
    api="https://api.github.com/repos/$DEPOT/releases/tags/v$VERSION"
    liste=$(curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" "$api") || echec "version v$VERSION introuvable sur $DEPOT (ou jeton refusé)"
    for nom in $(printf '%s' "$liste" | grep -o '"name": *"[^"]*"' | sed 's/.*: *"//; s/"$//' | grep -E "^(tronconneur-$VERSION\.tar\.gz\.part|SHA256SUMS$)"); do
      id=$(printf '%s' "$liste" | tr -d '\n' | sed "s/.*\"id\": *\([0-9]*\),[^{]*\"name\": *\"$nom\".*/\1/")
      dire "téléchargement de $nom…"
      curl -fL --progress-bar -H "Authorization: Bearer $GITHUB_TOKEN" -H "Accept: application/octet-stream" \
        -o "$tmp/$nom" "https://api.github.com/repos/$DEPOT/releases/assets/$id" || echec "téléchargement de $nom (code curl $?, $(df -h "$tmp" | awk 'NR==2 {print $4}') libres dans $tmp)"
    done
  else
    curl -fsSL -o "$tmp/SHA256SUMS" "$base/SHA256SUMS" || echec "version v$VERSION introuvable sur https://github.com/$DEPOT/releases (dépôt privé ? poser GITHUB_TOKEN)"
    for nom in $(awk '{print $2}' "$tmp/SHA256SUMS"); do
      dire "téléchargement de $nom…"
      curl -fL --progress-bar -o "$tmp/$nom" "$base/$nom" || echec "téléchargement de $nom (code curl $?, $(df -h "$tmp" | awk 'NR==2 {print $4}') libres dans $tmp)"
    done
  fi
  (cd "$tmp" && sha256sum -c SHA256SUMS >/dev/null) || echec "empreintes SHA256 fausses : téléchargement corrompu"
  dire "empreintes vérifiées"
}

charger() {
  if docker image inspect "$IMAGE" >/dev/null 2>&1; then
    dire "image $IMAGE déjà présente"
    return
  fi
  dire "chargement de l'image dans Docker (quelques minutes)…"
  if [ -n "${IMAGE_FICHIER:-}" ]; then
    docker load -i "$IMAGE_FICHIER" >/dev/null
  else
    telecharger
    cat "$tmp"/tronconneur-"$VERSION".tar.gz.part* | docker load >/dev/null     # recollage à la volée, sans copie
    rm -rf "$tmp"
    trap - EXIT
  fi
  docker image inspect "$IMAGE" >/dev/null 2>&1 || echec "le fichier chargé ne contient pas $IMAGE"
  dire "image $IMAGE chargée"
}

preparer_dossiers() {
  mkdir -p "$DONNEES/source" "$DONNEES/cible"
  chown -R "$UID_CONTENEUR" "$DONNEES/cible" 2>/dev/null || chmod -R a+rwX "$DONNEES/cible"
  chmod a+rX "$DONNEES" "$DONNEES/source"
  if [ ! -s "$DONNEES/.jeton" ]; then
    (umask 077; head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$DONNEES/.jeton")
  fi
}

demarrer() {
  if docker container inspect "$NOM" >/dev/null 2>&1; then
    docker rm -f "$NOM" >/dev/null
  fi
  # Docker publie le port en contournant le pare-feu de l'hôte (ufw, nftables) : sur un serveur qui a une interface
  # publique, poser ADRESSE sur l'adresse du réseau local pour ne pas exposer l'outil à Internet.
  docker run -d --init --name "$NOM" --restart unless-stopped -p "${ADRESSE:+$ADRESSE:}$PORT:8765" \
    -e "TRONCONNEUR_JETON=$(cat "$DONNEES/.jeton")" -v "$DONNEES:/donnees" "$IMAGE" >/dev/null
  dire "conteneur $NOM démarré sur le port $PORT${ADRESSE:+ de l'adresse $ADRESSE}"
}

lien() {
  jeton=$(cat "$DONNEES/.jeton")
  dire ""
  dire "Lien à donner aux opérateurs (il contient le jeton d'accès, à ne pas publier) :"
  if [ -n "$ADRESSE" ]; then
    dire "  http://$ADRESSE:$PORT/lancement.html?t=$jeton"
  else
    ip=$(hostname -I 2>/dev/null | awk '{print $1}')
    dire "  http://$(hostname):$PORT/lancement.html?t=$jeton"
    [ -n "$ip" ] && dire "  http://$ip:$PORT/lancement.html?t=$jeton"
  fi
  dire ""
  dire "Déposer les enregistrements à traiter dans $DONNEES/source ; les résultats arrivent dans $DONNEES/cible."
}

etat() {
  docker ps -a --filter "name=^$NOM$" --format 'conteneur {{.Names}} : {{.Status}} (image {{.Image}})'
  docker inspect --format 'santé : {{if .State.Health}}{{.State.Health.Status}}{{else}}inconnue{{end}}' "$NOM" 2>/dev/null || true
}

cmd=${1:-installer}
case "$cmd" in
  installer) verifier_docker; charger; preparer_dossiers; demarrer; sleep 3; etat; lien ;;
  maj)       verifier_docker; charger; preparer_dossiers; demarrer; sleep 3; etat; lien ;;
  lien)      lien ;;
  etat)      verifier_docker; etat ;;
  arreter)   verifier_docker; docker stop "$NOM" >/dev/null && dire "arrêté" ;;
  demarrer)  verifier_docker; preparer_dossiers; demarrer; lien ;;
  *)         echec "commande inconnue : $cmd (installer, maj, lien, etat, arreter, demarrer)" ;;
esac
