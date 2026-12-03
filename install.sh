#!/bin/sh
# Tronçonneur d'appels d'urgence : installation clé en main sur un serveur Debian (ou toute machine Linux avec Docker).
#
#   sh install.sh                 télécharge l'image (ou la charge depuis un fichier), prépare les dossiers, démarre, affiche le lien
#   sh install.sh lien            réaffiche le lien à donner aux opérateurs
#   sh install.sh etat            état du conteneur
#   sh install.sh arreter         arrête l'outil (les données restent dans le dossier de données)
#   sh install.sh demarrer        redémarre l'outil
#   sh install.sh maj             télécharge la version indiquée par VERSION et redémarre dessus
#   sh install.sh diagnostic      décrit la machine, Docker et l'état de l'outil (à joindre à un retour d'essai ;
#                                 n'affiche ni le jeton ni aucun nom d'enregistrement)
#
# Variables (facultatives, à poser avant la commande) :
#   DONNEES=/srv/tronconneur      dossier de données sur le serveur (source/ pour les appels, cible/ pour les résultats)
#   PORT=8765                     port d'écoute sur le serveur
#   ADRESSE=                      adresse du serveur sur laquelle publier le port (vide : toutes les interfaces ;
#                                 192.168.x.y pour le seul réseau local, 127.0.0.1 pour la seule machine)
#   VERSION=0.3.0a8              version de l'image à installer
#   IMAGE_FICHIER=…tar.gz         pour installer depuis un fichier déjà téléchargé au lieu d'Internet
#   DEPOT=cguyeux/tronconneur     dépôt GitHub qui publie les images
#   GITHUB_TOKEN=…                nécessaire seulement si le dépôt est privé
set -eu

DONNEES=${DONNEES:-/srv/tronconneur}
PORT=${PORT:-8765}
ADRESSE=${ADRESSE:-}
VERSION=${VERSION:-0.3.0a8}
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
  # Un essai précédent tué sans préavis (kill -9, coupure de courant) a pu laisser ses morceaux : on les retire
  # avant de compter la place libre, sinon ils s'accumulent (2,4 Go par essai) et finissent par bloquer l'installation.
  for reste in "$DONNEES"/.telechargement.*; do
    [ -d "$reste" ] || continue
    dire "restes d'un téléchargement interrompu retirés : $reste"
    rm -rf "$reste"
  done
  libre=$(df -Pk "$DONNEES" | awk 'NR==2 {print int($4 / 1048576)}')
  [ "${libre:-0}" -ge 3 ] || echec "moins de 3 Go libres dans $DONNEES (${libre:-0} Go) : libérer de la place ou poser DONNEES sur un disque plus grand"
  tmp=$(mktemp -d "$DONNEES/.telechargement.XXXXXX") || echec "impossible de créer un dossier temporaire dans $DONNEES"
  # Le piège EXIT ne court pas quand sh est arrêté par un signal (Ctrl-C, fermeture de la session, kill) : on
  # transforme ces signaux en sortie ordinaire, pour que les morceaux partiels soient retirés dans tous les cas.
  trap 'rm -rf "$tmp"' EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM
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
    trap - EXIT HUP INT TERM
  fi
  docker image inspect "$IMAGE" >/dev/null 2>&1 || echec "le fichier chargé ne contient pas $IMAGE"
  dire "image $IMAGE chargée"
}

preparer_dossiers() {
  mkdir -p "$DONNEES/source/depot" "$DONNEES/cible"
  chown -R "$UID_CONTENEUR" "$DONNEES/cible" 2>/dev/null || chmod -R a+rwX "$DONNEES/cible"
  chmod a+rX "$DONNEES" "$DONNEES/source"
  # seul sous-dossier de source/ où l'interface peut écrire ; le reste de la source reste à l'administrateur
  chown "$UID_CONTENEUR" "$DONNEES/source/depot" 2>/dev/null || chmod a+rwx "$DONNEES/source/depot"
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
  dire "Les enregistrements se déposent depuis la page (rangés dans $DONNEES/source/depot) ou se copient dans $DONNEES/source."
  dire "Les résultats arrivent dans $DONNEES/cible."
}

etat() {
  docker ps -a --filter "name=^$NOM$" --format 'conteneur {{.Names}} : {{.Status}} (image {{.Image}})'
  docker inspect --format 'santé : {{if .State.Health}}{{.State.Health.Status}}{{else}}inconnue{{end}}' "$NOM" 2>/dev/null || true
}

diagnostic() {
  # Tout est en lecture seule, et chaque ligne tolère l'absence de l'outil interrogé : le diagnostic sert justement
  # quand l'installation a échoué. Ni le jeton, ni les journaux, ni le contenu de source/ et cible/ ne sont affichés.
  dire "=== Tronçonneur : diagnostic du $(date -u '+%Y-%m-%d %H:%M') UTC ==="
  dire "(à copier tel quel dans un retour d'essai ; ne contient ni jeton ni nom d'enregistrement)"
  dire "install.sh : version visée $VERSION, dépôt $DEPOT, données $DONNEES, port $PORT, adresse ${ADRESSE:-toutes}"
  dire "système : $( (. /etc/os-release 2>/dev/null && printf '%s' "${PRETTY_NAME:-}") || true) ; noyau $(uname -r 2>/dev/null) ; $(uname -m 2>/dev/null)"
  dire "sh : $(readlink -f /bin/sh 2>/dev/null || echo inconnu) ; $(curl --version 2>/dev/null | awk 'NR==1 {print $1, $2}')"
  dire "processeur : $(awk -F': *' '/^model name/ {print $2; exit}' /proc/cpuinfo 2>/dev/null) ; $(nproc 2>/dev/null || echo '?') cœurs ; avx2 $(grep -qw avx2 /proc/cpuinfo 2>/dev/null && echo oui || echo non) ; avx512 $(grep -qw avx512f /proc/cpuinfo 2>/dev/null && echo oui || echo non)"
  dire "mémoire : $(awk '/^MemTotal/ {t=$2} /^MemAvailable/ {a=$2} END {printf "%.1f Go au total, %.1f Go disponibles", t/1048576, a/1048576}' /proc/meminfo 2>/dev/null)"
  dire "mandataire : $( [ -n "${https_proxy:-}${HTTPS_PROXY:-}${http_proxy:-}${HTTP_PROXY:-}" ] && echo 'variable de mandataire posée' || echo 'aucune variable de mandataire')"
  if [ -d "$DONNEES" ]; then
    dire "données : $(df -Ph "$DONNEES" 2>/dev/null | awk 'NR==2 {print $4 " libres sur " $2 " (" $1 ")"}')"
    dire "données : source $( [ -d "$DONNEES/source" ] && echo présent || echo absent) ; cible $( [ -d "$DONNEES/cible" ] && echo "présent, propriétaire $(stat -c %u "$DONNEES/cible" 2>/dev/null)" || echo absent) ; jeton $( [ -s "$DONNEES/.jeton" ] && echo présent || echo absent)"
    restes=0
    for reste in "$DONNEES"/.telechargement.*; do
      [ -d "$reste" ] && restes=$((restes + 1))
    done
    dire "données : $restes dossier(s) de téléchargement interrompu"
  else
    dire "données : $DONNEES n'existe pas"
  fi
  dire "dossier temporaire : $(df -Ph "${TMPDIR:-/tmp}" 2>/dev/null | awk 'NR==2 {print $4 " libres sur " $2 " (" $1 ")"}')"
  if ! command -v docker >/dev/null 2>&1; then
    dire "docker : non installé"
    return 0
  fi
  dire "docker : client $(docker version --format '{{.Client.Version}}' 2>/dev/null || echo '?')"
  if ! docker info >/dev/null 2>&1; then
    dire "docker : démon inaccessible (lancer avec sudo, ou ajouter l'utilisateur au groupe docker)"
    return 0
  fi
  dire "docker : serveur $(docker info --format '{{.ServerVersion}}, stockage {{.Driver}}, racine {{.DockerRootDir}}' 2>/dev/null || echo '?')"
  dire "docker : $(df -Ph "$(docker info --format '{{.DockerRootDir}}' 2>/dev/null)" 2>/dev/null | awk 'NR==2 {print $4 " libres sur " $2 " pour les images"}')"
  if docker image inspect "$IMAGE" >/dev/null 2>&1; then
    dire "image : $IMAGE présente, $(docker image inspect --format '{{.Size}}' "$IMAGE" 2>/dev/null | awk '{printf "%.2f Go", $1 / 1e9}')"
  else
    dire "image : $IMAGE absente ; images tronconneur présentes : $(docker images --format '{{.Repository}}:{{.Tag}}' 2>/dev/null | grep '^tronconneur' | tr '\n' ' ')"
  fi
  if docker container inspect "$NOM" >/dev/null 2>&1; then
    dire "conteneur : $(docker inspect --format '{{.State.Status}}, santé {{if .State.Health}}{{.State.Health.Status}}{{else}}inconnue{{end}}, image {{.Config.Image}}, {{.RestartCount}} redémarrage(s), code de sortie {{.State.ExitCode}}' "$NOM" 2>/dev/null)"
    dire "conteneur : port publié $(docker port "$NOM" 8765 2>/dev/null | tr '\n' ' ')"
    cible=${ADRESSE:-127.0.0.1}
    if [ "$(docker inspect --format '{{.State.Running}}' "$NOM" 2>/dev/null)" != true ]; then
      dire "http : non vérifié, le conteneur ne tourne pas (sudo sh install.sh demarrer)"
    else
      dire "http : page de lancement $(curl -s -o /dev/null -m 5 -w '%{http_code}' "http://$cible:$PORT/lancement.html" 2>/dev/null || true) (attendu 200) ; données sans jeton $(curl -s -o /dev/null -m 5 -w '%{http_code}' "http://$cible:$PORT/api/etat" 2>/dev/null || true) (attendu 403)"
    fi
  else
    dire "conteneur : $NOM absent"
  fi
  dire "=== fin du diagnostic ==="
}

cmd=${1:-installer}
case "$cmd" in
  installer) verifier_docker; charger; preparer_dossiers; demarrer; sleep 3; etat; lien ;;
  maj)       verifier_docker; charger; preparer_dossiers; demarrer; sleep 3; etat; lien ;;
  lien)      lien ;;
  diagnostic) diagnostic ;;
  etat)      verifier_docker; etat ;;
  arreter)   verifier_docker; docker stop "$NOM" >/dev/null && dire "arrêté" ;;
  demarrer)  verifier_docker; preparer_dossiers; demarrer; lien ;;
  *)         echec "commande inconnue : $cmd (installer, maj, lien, etat, diagnostic, arreter, demarrer)" ;;
esac
