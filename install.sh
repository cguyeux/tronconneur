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
#   VERSION=0.3.0a9              version de l'image à installer
#   IMAGE_FICHIER=…tar.gz         pour installer depuis un fichier déjà téléchargé au lieu d'Internet
#   DEPOT=cguyeux/tronconneur     dépôt GitHub qui publie les images
#   GITHUB_TOKEN=…                nécessaire seulement si le dépôt est privé
#   LANGUE=fr|en|pt               langue des messages ; sans elle, celle du système (autre que français et portugais :
#                                 anglais ; système sans langue réglée : français)
#
# Messages in English: sudo LANGUE=en sh install.sh      Mensagens em português: sudo LANGUE=pt sh install.sh
set -eu

DONNEES=${DONNEES:-/srv/tronconneur}
PORT=${PORT:-8765}
ADRESSE=${ADRESSE:-}
VERSION=${VERSION:-0.3.0a9}
DEPOT=${DEPOT:-cguyeux/tronconneur}
IMAGE=tronconneur:$VERSION
NOM=tronconneur
UID_CONTENEUR=10001

LANGUE=${LANGUE:-${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}}
case "$LANGUE" in
  ""|C|C.*|POSIX|fr*) LANGUE=fr ;;
  pt*) LANGUE=pt ;;
  *) LANGUE=en ;;
esac

# t "français" "english" "português" : rend la version de la langue choisie
t() {
  case "$LANGUE" in
    en) printf '%s' "$2" ;;
    pt) printf '%s' "$3" ;;
    *) printf '%s' "$1" ;;
  esac
}

dire() { printf '%s\n' "$*"; }
echec() { dire "$(t "ERREUR :" "ERROR:" "ERRO:") $*" >&2; exit 1; }

verifier_docker() {
  command -v docker >/dev/null 2>&1 || echec "$(t "Docker n'est pas installé. Sur Debian : https://docs.docker.com/engine/install/debian/ (paquets docker-ce), puis relancer." \
    "Docker is not installed. On Debian: https://docs.docker.com/engine/install/debian/ (docker-ce packages), then run again." \
    "O Docker não está instalado. Em Debian: https://docs.docker.com/engine/install/debian/ (pacotes docker-ce) e voltar a executar.")"
  docker info >/dev/null 2>&1 || echec "$(t "Docker est installé mais inaccessible : lancer ce script avec sudo, ou ajouter l'utilisateur au groupe docker." \
    "Docker is installed but not accessible: run this script with sudo, or add the user to the docker group." \
    "O Docker está instalado mas inacessível: executar este script com sudo, ou acrescentar o utilizador ao grupo docker.")"
}

echec_telechargement() {   # nom de l'actif, code de retour de curl
  libres=$(df -h "$tmp" | awk 'NR==2 {print $4}')
  echec "$(t "téléchargement de $1 (code curl $2, $libres libres dans $tmp)" \
    "download of $1 failed (curl code $2, $libres free in $tmp)" \
    "falhou a transferência de $1 (código curl $2, $libres livres em $tmp)")"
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
    dire "$(t "restes d'un téléchargement interrompu retirés : $reste" \
    "leftovers of an interrupted download removed: $reste" \
    "restos de uma transferência interrompida removidos: $reste")"
    rm -rf "$reste"
  done
  libre=$(df -Pk "$DONNEES" | awk 'NR==2 {print int($4 / 1048576)}')
  [ "${libre:-0}" -ge 3 ] || echec "$(t "moins de 3 Go libres dans $DONNEES (${libre:-0} Go) : libérer de la place ou poser DONNEES sur un disque plus grand" \
    "less than 3 GB free in $DONNEES (${libre:-0} GB): free some space or set DONNEES to a larger disk" \
    "menos de 3 GB livres em $DONNEES (${libre:-0} GB): libertar espaço ou apontar DONNEES para um disco maior")"
  tmp=$(mktemp -d "$DONNEES/.telechargement.XXXXXX") || echec "$(t "impossible de créer un dossier temporaire dans $DONNEES" \
    "cannot create a temporary folder in $DONNEES" \
    "não é possível criar uma pasta temporária em $DONNEES")"
  # Le piège EXIT ne court pas quand sh est arrêté par un signal (Ctrl-C, fermeture de la session, kill) : on
  # transforme ces signaux en sortie ordinaire, pour que les morceaux partiels soient retirés dans tous les cas.
  trap 'rm -rf "$tmp"' EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM
  base="https://github.com/$DEPOT/releases/download/v$VERSION"
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    # dépôt privé : passer par l'API pour chaque actif
    api="https://api.github.com/repos/$DEPOT/releases/tags/v$VERSION"
    liste=$(curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" "$api") || echec "$(t "version v$VERSION introuvable sur $DEPOT (ou jeton refusé)" \
    "version v$VERSION not found on $DEPOT (or token refused)" \
    "versão v$VERSION não encontrada em $DEPOT (ou token recusado)")"
    for nom in $(printf '%s' "$liste" | grep -o '"name": *"[^"]*"' | sed 's/.*: *"//; s/"$//' | grep -E "^(tronconneur-$VERSION\.tar\.gz\.part|SHA256SUMS$)"); do
      id=$(printf '%s' "$liste" | tr -d '\n' | sed "s/.*\"id\": *\([0-9]*\),[^{]*\"name\": *\"$nom\".*/\1/")
      dire "$(t "téléchargement de" "downloading" "a transferir") $nom…"
      curl -fL --progress-bar -H "Authorization: Bearer $GITHUB_TOKEN" -H "Accept: application/octet-stream" \
        -o "$tmp/$nom" "https://api.github.com/repos/$DEPOT/releases/assets/$id" || echec_telechargement "$nom" "$?"
    done
  else
    curl -fsSL -o "$tmp/SHA256SUMS" "$base/SHA256SUMS" || echec "$(t "version v$VERSION introuvable sur https://github.com/$DEPOT/releases (dépôt privé ? poser GITHUB_TOKEN)" \
    "version v$VERSION not found on https://github.com/$DEPOT/releases (private repository? set GITHUB_TOKEN)" \
    "versão v$VERSION não encontrada em https://github.com/$DEPOT/releases (repositório privado? definir GITHUB_TOKEN)")"
    for nom in $(awk '{print $2}' "$tmp/SHA256SUMS"); do
      dire "$(t "téléchargement de" "downloading" "a transferir") $nom…"
      curl -fL --progress-bar -o "$tmp/$nom" "$base/$nom" || echec_telechargement "$nom" "$?"
    done
  fi
  (cd "$tmp" && sha256sum -c SHA256SUMS >/dev/null) || echec "$(t "empreintes SHA256 fausses : téléchargement corrompu" \
    "wrong SHA256 checksums: the download is corrupted" \
    "somas SHA256 erradas: transferência corrompida")"
  dire "$(t "empreintes vérifiées" "checksums verified" "somas de verificação confirmadas")"
}

charger() {
  if docker image inspect "$IMAGE" >/dev/null 2>&1; then
    dire "$(t "image $IMAGE déjà présente" "image $IMAGE already present" "a imagem $IMAGE já existe")"
    return
  fi
  dire "$(t "chargement de l'image dans Docker (quelques minutes)…" \
    "loading the image into Docker (a few minutes)…" \
    "a carregar a imagem no Docker (alguns minutos)…")"
  if [ -n "${IMAGE_FICHIER:-}" ]; then
    docker load -i "$IMAGE_FICHIER" >/dev/null
  else
    telecharger
    cat "$tmp"/tronconneur-"$VERSION".tar.gz.part* | docker load >/dev/null     # recollage à la volée, sans copie
    rm -rf "$tmp"
    trap - EXIT HUP INT TERM
  fi
  docker image inspect "$IMAGE" >/dev/null 2>&1 || echec "$(t "le fichier chargé ne contient pas $IMAGE" \
    "the loaded file does not contain $IMAGE" \
    "o ficheiro carregado não contém $IMAGE")"
  dire "$(t "image $IMAGE chargée" "image $IMAGE loaded" "imagem $IMAGE carregada")"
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
  dire "$(t "conteneur $NOM démarré sur le port $PORT" "container $NOM started on port $PORT" "contentor $NOM iniciado na porta $PORT")${ADRESSE:+ $(t "de l'adresse" "of address" "do endereço") $ADRESSE}"
}

lien() {
  jeton=$(cat "$DONNEES/.jeton")
  dire ""
  dire "$(t "Lien à donner aux opérateurs (il contient le jeton d'accès, à ne pas publier) :" \
    "Link to give to the operators (it contains the access token, do not publish it):" \
    "Ligação a dar aos operadores (contém o token de acesso, não publicar):")"
  if [ -n "$ADRESSE" ]; then
    dire "  http://$ADRESSE:$PORT/lancement.html?t=$jeton"
  else
    ip=$(hostname -I 2>/dev/null | awk '{print $1}')
    dire "  http://$(hostname):$PORT/lancement.html?t=$jeton"
    [ -n "$ip" ] && dire "  http://$ip:$PORT/lancement.html?t=$jeton"
  fi
  dire ""
  dire "$(t "Les enregistrements se déposent depuis la page (rangés dans $DONNEES/source/depot) ou se copient dans $DONNEES/source." \
    "Upload the recordings from the page (stored in $DONNEES/source/depot) or copy them into $DONNEES/source." \
    "As gravações carregam-se a partir da página (guardadas em $DONNEES/source/depot) ou copiam-se para $DONNEES/source.")"
  dire "$(t "Les résultats arrivent dans" "Results are written to" "Os resultados são escritos em") $DONNEES/cible."
}

etat() {
  docker ps -a --filter "name=^$NOM$" \
    --format "$(t 'conteneur {{.Names}} :' 'container {{.Names}}:' 'contentor {{.Names}}:') {{.Status}} (image {{.Image}})"
  sante="{{if .State.Health}}{{.State.Health.Status}}{{else}}$(t inconnue unknown desconhecida){{end}}"
  docker inspect --format "$(t 'santé :' 'health:' 'estado de saúde:') $sante" "$NOM" 2>/dev/null || true
}

diagnostic() {
  # Tout est en lecture seule, et chaque ligne tolère l'absence de l'outil interrogé : le diagnostic sert justement
  # quand l'installation a échoué. Ni le jeton, ni les journaux, ni le contenu de source/ et cible/ ne sont affichés.
  oui=$(t oui yes sim); non=$(t non no não)
  present=$(t présent present presente); absent=$(t absent missing ausente)
  inconnu=$(t inconnu unknown desconhecido)
  quand=$(date -u '+%Y-%m-%d %H:%M')
  dire "$(t "=== Tronçonneur : diagnostic du $quand UTC ===" "=== Tronçonneur: diagnostic of $quand UTC ===" "=== Tronçonneur: diagnóstico de $quand UTC ===")"
  dire "$(t "(à copier tel quel dans un retour d'essai ; ne contient ni jeton ni nom d'enregistrement)" \
    "(paste as is into a trial report; contains neither the token nor any recording name)" \
    "(copiar tal e qual para um relatório de ensaio; não contém o token nem nomes de gravações)")"
  dire "install.sh : $(t "version visée $VERSION, dépôt $DEPOT, données $DONNEES, port $PORT, adresse" \
    "target version $VERSION, repository $DEPOT, data $DONNEES, port $PORT, address" \
    "versão pretendida $VERSION, repositório $DEPOT, dados $DONNEES, porta $PORT, endereço") ${ADRESSE:-$(t toutes all todos)}"
  systeme=$( (. /etc/os-release 2>/dev/null && printf '%s' "${PRETTY_NAME:-}") || true)
  dire "$(t "système :" "system:" "sistema:") $systeme ; $(t noyau kernel núcleo) $(uname -r 2>/dev/null) ; $(uname -m 2>/dev/null)"
  dire "sh : $(readlink -f /bin/sh 2>/dev/null || echo "$inconnu") ; $(curl --version 2>/dev/null | awk 'NR==1 {print $1, $2}')"
  modele=$(awk -F': *' '/^model name/ {print $2; exit}' /proc/cpuinfo 2>/dev/null)
  coeurs=$(nproc 2>/dev/null || echo '?')
  avx2=$(grep -qw avx2 /proc/cpuinfo 2>/dev/null && echo "$oui" || echo "$non")
  avx512=$(grep -qw avx512f /proc/cpuinfo 2>/dev/null && echo "$oui" || echo "$non")
  dire "$(t "processeur :" "processor:" "processador:") $modele ; $coeurs $(t cœurs cores núcleos) ; avx2 $avx2 ; avx512 $avx512"
  total=$(awk '/^MemTotal/ {printf "%.1f", $2/1048576}' /proc/meminfo 2>/dev/null)
  dispo=$(awk '/^MemAvailable/ {printf "%.1f", $2/1048576}' /proc/meminfo 2>/dev/null)
  dire "$(t "mémoire : $total Go au total, $dispo Go disponibles" "memory: $total GB total, $dispo GB available" "memória: $total GB no total, $dispo GB disponíveis")"
  if [ -n "${https_proxy:-}${HTTPS_PROXY:-}${http_proxy:-}${HTTP_PROXY:-}" ]; then
    dire "$(t "mandataire : variable de mandataire posée" "proxy: a proxy variable is set" "proxy: há uma variável de proxy definida")"
  else
    dire "$(t "mandataire : aucune variable de mandataire" "proxy: no proxy variable" "proxy: nenhuma variável de proxy")"
  fi
  donnees=$(t "données :" "data:" "dados:")
  libres_sur=$(t "libres sur" "free of" "livres de")
  if [ -d "$DONNEES" ]; then
    dire "$donnees $(df -Ph "$DONNEES" 2>/dev/null | awk -v m="$libres_sur" 'NR==2 {print $4 " " m " " $2 " (" $1 ")"}')"
    source_ici=$([ -d "$DONNEES/source" ] && echo "$present" || echo "$absent")
    cible_ici=$([ -d "$DONNEES/cible" ] && echo "$present, $(t propriétaire owner proprietário) $(stat -c %u "$DONNEES/cible" 2>/dev/null)" || echo "$absent")
    jeton_ici=$([ -s "$DONNEES/.jeton" ] && echo "$present" || echo "$absent")
    dire "$donnees source $source_ici ; cible $cible_ici ; $(t jeton token token) $jeton_ici"
    restes=0
    for reste in "$DONNEES"/.telechargement.*; do
      [ -d "$reste" ] && restes=$((restes + 1))
    done
    dire "$donnees $restes $(t "dossier(s) de téléchargement interrompu" "interrupted download folder(s)" "pasta(s) de transferência interrompida")"
  else
    dire "$donnees $DONNEES $(t "n'existe pas" "does not exist" "não existe")"
  fi
  dire "$(t "dossier temporaire :" "temporary folder:" "pasta temporária:") $(df -Ph "${TMPDIR:-/tmp}" 2>/dev/null | awk -v m="$libres_sur" 'NR==2 {print $4 " " m " " $2 " (" $1 ")"}')"
  if ! command -v docker >/dev/null 2>&1; then
    dire "docker : $(t "non installé" "not installed" "não instalado")"
    return 0
  fi
  dire "docker : client $(docker version --format '{{.Client.Version}}' 2>/dev/null || echo '?')"
  if ! docker info >/dev/null 2>&1; then
    dire "docker : $(t "démon inaccessible (lancer avec sudo, ou ajouter l'utilisateur au groupe docker)" \
      "daemon not accessible (run with sudo, or add the user to the docker group)" \
      "serviço inacessível (executar com sudo, ou acrescentar o utilizador ao grupo docker)")"
    return 0
  fi
  format="{{.ServerVersion}}, $(t stockage storage armazenamento) {{.Driver}}, $(t racine root raiz) {{.DockerRootDir}}"
  dire "docker : $(t serveur server servidor) $(docker info --format "$format" 2>/dev/null || echo '?')"
  racine=$(docker info --format '{{.DockerRootDir}}' 2>/dev/null)
  dire "docker : $(df -Ph "$racine" 2>/dev/null | awk -v m="$libres_sur" -v f="$(t "pour les images" "for images" "para as imagens")" 'NR==2 {print $4 " " m " " $2 " " f}')"
  if docker image inspect "$IMAGE" >/dev/null 2>&1; then
    taille=$(docker image inspect --format '{{.Size}}' "$IMAGE" 2>/dev/null | awk -v u="$(t Go GB GB)" '{printf "%.2f %s", $1 / 1e9, u}')
    dire "image : $IMAGE $(t présente present presente), $taille"
  else
    autres=$(docker images --format '{{.Repository}}:{{.Tag}}' 2>/dev/null | grep '^tronconneur' | tr '\n' ' ')
    dire "image : $IMAGE $(t absente missing ausente) ; $(t "images tronconneur présentes :" "tronconneur images present:" "imagens tronconneur presentes:") $autres"
  fi
  conteneur=$(t "conteneur :" "container:" "contentor:")
  if docker container inspect "$NOM" >/dev/null 2>&1; then
    sante="{{if .State.Health}}{{.State.Health.Status}}{{else}}$inconnu{{end}}"
    dire "$conteneur $(docker inspect --format "{{.State.Status}}, $(t santé health saúde) $sante, image {{.Config.Image}}, {{.RestartCount}} $(t "redémarrage(s), code de sortie" "restart(s), exit code" "reinício(s), código de saída") {{.State.ExitCode}}" "$NOM" 2>/dev/null)"
    dire "$conteneur $(t "port publié" "published port" "porta publicada") $(docker port "$NOM" 8765 2>/dev/null | tr '\n' ' ')"
    cible=${ADRESSE:-127.0.0.1}
    if [ "$(docker inspect --format '{{.State.Running}}' "$NOM" 2>/dev/null)" != true ]; then
      dire "$(t "http : non vérifié, le conteneur ne tourne pas" "http: not checked, the container is not running" "http: não verificado, o contentor não está em execução") (sudo sh install.sh demarrer)"
    else
      page=$(curl -s -o /dev/null -m 5 -w '%{http_code}' "http://$cible:$PORT/lancement.html" 2>/dev/null || true)
      sans=$(curl -s -o /dev/null -m 5 -w '%{http_code}' "http://$cible:$PORT/api/etat" 2>/dev/null || true)
      dire "$(t "http : page de lancement $page (attendu 200) ; données sans jeton $sans (attendu 403)" \
        "http: start page $page (expected 200); data without token $sans (expected 403)" \
        "http: página inicial $page (esperado 200); dados sem token $sans (esperado 403)")"
    fi
  else
    dire "$conteneur $NOM $absent"
  fi
  dire "$(t "=== fin du diagnostic ===" "=== end of diagnostic ===" "=== fim do diagnóstico ===")"
}

cmd=${1:-installer}
case "$cmd" in
  installer) verifier_docker; charger; preparer_dossiers; demarrer; sleep 3; etat; lien ;;
  maj)       verifier_docker; charger; preparer_dossiers; demarrer; sleep 3; etat; lien ;;
  lien)      lien ;;
  diagnostic) diagnostic ;;
  etat)      verifier_docker; etat ;;
  arreter)   verifier_docker; docker stop "$NOM" >/dev/null && dire "$(t "arrêté" stopped parado)" ;;
  demarrer)  verifier_docker; preparer_dossiers; demarrer; lien ;;
  *)         echec "$(t "commande inconnue :" "unknown command:" "comando desconhecido:") $cmd (installer, maj, lien, etat, diagnostic, arreter, demarrer)" ;;
esac
