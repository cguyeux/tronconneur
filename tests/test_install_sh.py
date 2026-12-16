"""Tests de install.sh, sans réseau ni Docker : faux curl, faux docker et faux df posés en tête du PATH.

Le script tourne sous le sh de la machine (dash sur Debian, bash sur d'autres systèmes) et sous tout shell
supplémentaire donné par TRONCONNEUR_TEST_SH (chemins séparés par « : »), pour rejouer sous dash ailleurs que sur
Debian. Ce qui est vérifié : l'installation complète par les deux voies (dépôt privé avec jeton, dépôt public), le
recollage des morceaux, le retrait des morceaux partiels après un arrêt par signal, le retrait des restes d'un essai
précédent, et le diagnostic (lecture seule, sans jeton ni nom d'enregistrement).
"""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

# TRONCONNEUR_INSTALL_SH : rejouer ces tests contre un autre exemplaire du script (une version antérieure, par exemple)
INSTALL = Path(os.environ.get("TRONCONNEUR_INSTALL_SH") or Path(__file__).resolve().parents[1] / "install.sh")
VERSION = "9.9.9t1"
MORCEAUX = {f"tronconneur-{VERSION}.tar.gz.partaa": b"A" * 5000, f"tronconneur-{VERSION}.tar.gz.partab": b"B" * 3000}
JETON_OUTIL = "c0ffee" * 8                      # jeton de l'outil (fichier .jeton), à ne jamais voir dans un diagnostic


def _shells():
    trouves = [shutil.which("sh")]
    trouves += [shutil.which(nom) for nom in ("dash",)]
    trouves += [c for c in os.environ.get("TRONCONNEUR_TEST_SH", "").split(os.pathsep) if c]
    vus, liste = set(), []
    for chemin in trouves:
        if chemin and os.path.realpath(chemin) not in vus:
            vus.add(os.path.realpath(chemin))
            liste.append(chemin)
    return liste


pytestmark = pytest.mark.skipif(not _shells(), reason="aucun sh sur cette machine")

FAUX_CURL = r"""#!/bin/sh
# faux curl : sert la liste des actifs et les actifs depuis $FAUX_DEPOT ; $FAUX_LENT fait durer un téléchargement
sortie=""; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) sortie=$2; shift 2 ;;
    -H|-m|-w) shift 2 ;;
    -*) shift ;;
    *) url=$1; shift ;;
  esac
done
echo "$url" >> "$FAUX_ETAT/curl.log"
servir() {
  if [ -n "${FAUX_LENT:-}" ]; then
    echo partiel > "$sortie"
    : > "$FAUX_ETAT/en_cours"
    @SLEEP@ "$FAUX_LENT"
  fi
  cp "$FAUX_DEPOT/$1" "$sortie"
}
case "$url" in
  */releases/tags/*)      cat "$FAUX_DEPOT/liste.json" ;;
  */releases/assets/*)    servir "$(cat "$FAUX_DEPOT/ids/${url##*/}")" ;;
  */releases/download/*)  servir "${url##*/}" ;;
  http://*/lancement.html) printf 200 ;;
  http://*/api/etat)      printf 403 ;;
  --version|"")           echo "curl 0.0 (faux)" ;;
  *) exit 22 ;;
esac
"""

FAUX_DOCKER = r"""#!/bin/sh
# faux docker : garde son état dans $FAUX_ETAT et la trace de chaque appel dans docker.log
echo "$*" >> "$FAUX_ETAT/docker.log"
case "$1" in
  info)      [ -e "$FAUX_ETAT/sans_demon" ] && exit 1; echo "29.1.0, stockage overlay2, racine /var/lib/docker" ;;
  version)   echo 29.1.0 ;;
  load)      sha256sum | cut -d' ' -f1 > "$FAUX_ETAT/charge"; : > "$FAUX_ETAT/image" ;;
  image)     [ -e "$FAUX_ETAT/image" ] || exit 1; echo 3260000000 ;;
  images)    : ;;
  container) [ -e "$FAUX_ETAT/conteneur" ] || exit 1 ;;
  run)       : > "$FAUX_ETAT/conteneur" ;;
  rm)        rm -f "$FAUX_ETAT/conteneur" ;;
  ps)        echo "conteneur tronconneur : Up 3 seconds" ;;
  inspect)   case "$*" in *State.Running*) [ -e "$FAUX_ETAT/arrete" ] && echo false || echo true ;; *) echo "running, santé healthy" ;; esac ;;
  port)      echo "0.0.0.0:8765" ;;
  *)         : ;;
esac
"""

FAUX_DF = r"""#!/bin/sh
# faux df : $FAUX_DF_KO impose la place libre (en Ko) ; sinon le vrai df
if [ -n "${FAUX_DF_KO:-}" ]; then
  echo "Filesystem 1024-blocks Used Available Capacity Mounted on"
  echo "/dev/faux 100000000 1 $FAUX_DF_KO 1% /"
else
  exec @DF@ "$@"
fi
"""


class Banc:
    """Un dossier de données, un faux dépôt de versions et les faux outils, pour un essai de install.sh."""

    def __init__(self, racine: Path, shell: str):
        self.shell = shell
        self.donnees = racine / "donnees"
        self.etat = racine / "etat"
        self.depot = racine / "depot"
        self.bin = racine / "bin"
        for d in (self.etat, self.depot / "ids", self.bin):
            d.mkdir(parents=True)
        sommes = "".join(f"{hashlib.sha256(c).hexdigest()}  {n}\n" for n, c in MORCEAUX.items())
        actifs = dict(MORCEAUX, SHA256SUMS=sommes.encode())
        liste = {"url": "https://api.github.com/repos/x/y/releases/1", "id": 1, "author": {"login": "x", "id": 7},
                 "tag_name": f"v{VERSION}", "name": "Tronçonneur (essai)", "assets": []}
        for i, (nom, contenu) in enumerate(actifs.items(), start=101):
            (self.depot / nom).write_bytes(contenu)
            (self.depot / "ids" / str(i)).write_text(nom)
            liste["assets"].append({"url": f"https://api.github.com/repos/x/y/releases/assets/{i}", "id": i,
                                    "node_id": "RA_x", "name": nom, "label": "", "uploader": {"login": "x", "id": 7},
                                    "content_type": "application/octet-stream", "size": len(contenu)})
        (self.depot / "liste.json").write_text(json.dumps(liste, indent=2, ensure_ascii=False))
        faux = {"curl": FAUX_CURL.replace("@SLEEP@", shutil.which("sleep") or "sleep"), "docker": FAUX_DOCKER,
                "df": FAUX_DF.replace("@DF@", shutil.which("df") or "df"), "sleep": "#!/bin/sh\nexit 0\n"}
        for nom, texte in faux.items():
            (self.bin / nom).write_text(texte)
            (self.bin / nom).chmod(0o755)

    def env(self, **plus):
        e = {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "DONNEES": str(self.donnees), "VERSION": VERSION,
             "FAUX_DEPOT": str(self.depot), "FAUX_ETAT": str(self.etat), "HOME": str(self.etat), "LC_ALL": "C"}
        e.update({k: str(v) for k, v in plus.items()})
        return e

    def lancer(self, *args, **plus):
        return subprocess.run([self.shell, str(INSTALL), *args], env=self.env(**plus), capture_output=True, text=True,
                              timeout=60)

    def demarrer(self, *args, **plus):
        return subprocess.Popen([self.shell, str(INSTALL), *args], env=self.env(**plus), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, start_new_session=True)

    def restes(self):
        return sorted(p.name for p in self.donnees.glob(".telechargement.*")) if self.donnees.exists() else []

    def docker(self):
        journal = self.etat / "docker.log"
        return journal.read_text().splitlines() if journal.exists() else []


@pytest.fixture(params=_shells(), ids=lambda c: Path(os.path.realpath(c)).name)
def banc(tmp_path, request):
    return Banc(tmp_path, request.param)


@pytest.mark.parametrize("jeton_github", ["ghp_essai", ""], ids=["depot_prive", "depot_public"])
def test_installation_complete(banc, jeton_github):
    r = banc.lancer(GITHUB_TOKEN=jeton_github) if jeton_github else banc.lancer()
    assert r.returncode == 0, r.stdout + r.stderr
    assert "empreintes vérifiées" in r.stdout and f"image tronconneur:{VERSION} chargée" in r.stdout
    # les morceaux ont été recollés dans l'ordre et passés entiers à docker load
    assert (banc.etat / "charge").read_text().strip() == hashlib.sha256(b"".join(MORCEAUX.values())).hexdigest()
    assert banc.restes() == []
    jeton = (banc.donnees / ".jeton").read_text()
    assert len(jeton) == 48 and (banc.donnees / ".jeton").stat().st_mode & 0o077 == 0
    assert f"/lancement.html?t={jeton}" in r.stdout
    lancement = [l for l in banc.docker() if l.startswith("run ")]
    assert len(lancement) == 1 and "-p 8765:8765" in lancement[0] and f"{banc.donnees}:/donnees" in lancement[0]
    assert (banc.donnees / "source").is_dir() and (banc.donnees / "cible").is_dir()
    assert (banc.donnees / "source" / "depot").is_dir()


def test_adresse_restreint_la_publication_du_port(banc):
    r = banc.lancer(GITHUB_TOKEN="ghp_essai", ADRESSE="127.0.0.1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert any("-p 127.0.0.1:8765:8765" in l for l in banc.docker() if l.startswith("run "))
    assert "http://127.0.0.1:8765/lancement.html?t=" in r.stdout


def test_image_deja_presente_ne_retelecharge_pas(banc):
    (banc.etat / "image").touch()
    r = banc.lancer(GITHUB_TOKEN="ghp_essai")
    assert r.returncode == 0 and "déjà présente" in r.stdout
    assert not (banc.etat / "curl.log").exists()


def test_empreinte_fausse_refuse_et_nettoie(banc):
    (banc.depot / f"tronconneur-{VERSION}.tar.gz.partab").write_bytes(b"corrompu")
    r = banc.lancer(GITHUB_TOKEN="ghp_essai")
    assert r.returncode == 1 and "empreintes SHA256 fausses" in r.stderr
    assert banc.restes() == [] and not any(l.startswith(("load", "run")) for l in banc.docker())


@pytest.mark.parametrize("signal_envoye,au_groupe,code", [
    (signal.SIGINT, True, 130),        # Ctrl-C au clavier : tout le groupe de processus reçoit le signal
    (signal.SIGHUP, True, 129),        # session ssh fermée
    (signal.SIGTERM, False, 143),      # kill du seul script : sh attend la fin de curl, puis nettoie
], ids=["ctrl_c", "session_fermee", "kill_du_script"])
def test_arret_par_signal_retire_les_morceaux(banc, signal_envoye, au_groupe, code):
    p = banc.demarrer(GITHUB_TOKEN="ghp_essai", FAUX_LENT=30 if au_groupe else 2)
    try:
        fin = time.time() + 20
        while not (banc.etat / "en_cours").exists():
            assert time.time() < fin and p.poll() is None, "le téléchargement n'a pas commencé"
            time.sleep(0.05)
        assert len(banc.restes()) == 1                      # le morceau partiel est bien dans le dossier de données
        if au_groupe:
            os.killpg(p.pid, signal_envoye)
        else:
            os.kill(p.pid, signal_envoye)
        sortie, _ = p.communicate(timeout=20)
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
    assert p.returncode == code, sortie
    assert banc.restes() == []
    assert not any(l.startswith(("load", "run")) for l in banc.docker())


def test_restes_d_un_essai_tue_retires_avant_le_controle_de_place(banc):
    vieux = banc.donnees / ".telechargement.Ab12Cd"
    vieux.mkdir(parents=True)
    (vieux / "partaa").write_bytes(b"x" * 100)
    # disque annoncé plein : l'installation refuse, mais les restes sont retirés d'abord et le message les nomme
    r = banc.lancer(GITHUB_TOKEN="ghp_essai", FAUX_DF_KO=1024)
    assert r.returncode == 1 and "moins de 3 Go libres" in r.stderr
    assert "restes d'un téléchargement interrompu retirés" in r.stdout and banc.restes() == []
    # place revenue : la même commande aboutit
    r = banc.lancer(GITHUB_TOKEN="ghp_essai")
    assert r.returncode == 0 and banc.restes() == []


def _arbre(racine: Path):
    return sorted((str(p.relative_to(racine)), p.stat().st_mtime_ns) for p in racine.rglob("*"))


def test_diagnostic_lecture_seule_sans_jeton_ni_nom_d_enregistrement(banc):
    assert banc.lancer(GITHUB_TOKEN="ghp_essai").returncode == 0
    (banc.donnees / ".jeton").write_text(JETON_OUTIL)
    (banc.donnees / "source" / "appel_0612345678_dupont.wav").write_bytes(b"x")
    (banc.etat / "docker.log").unlink()
    avant = _arbre(banc.donnees)
    r = banc.lancer("diagnostic", GITHUB_TOKEN="ghp_secret_github")
    assert r.returncode == 0, r.stdout + r.stderr
    for attendu in ("version visée", "processeur", "mémoire", "docker : serveur", f"image : tronconneur:{VERSION} présente",
                    "conteneur :", "page de lancement 200", "sans jeton 403", "fin du diagnostic"):
        assert attendu in r.stdout, attendu
    for secret in (JETON_OUTIL, "ghp_secret_github", "dupont", "0612345678"):
        assert secret not in r.stdout + r.stderr
    assert _arbre(banc.donnees) == avant
    assert {l.split()[0] for l in banc.docker()} <= {"info", "version", "image", "images", "container", "inspect", "port"}


def test_diagnostic_conteneur_arrete_n_interroge_pas_le_port(banc):
    # un autre service peut écouter sur le même port : sa réponse ne doit pas passer pour celle de l'outil
    assert banc.lancer(GITHUB_TOKEN="ghp_essai").returncode == 0
    (banc.etat / "arrete").touch()
    (banc.etat / "curl.log").unlink()
    r = banc.lancer("diagnostic")
    assert r.returncode == 0 and "http : non vérifié" in r.stdout
    assert not (banc.etat / "curl.log").exists() or "lancement.html" not in (banc.etat / "curl.log").read_text()


def test_diagnostic_aboutit_quand_rien_n_est_installe(banc):
    (banc.etat / "sans_demon").touch()
    r = banc.lancer("diagnostic")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "n'existe pas" in r.stdout and "démon inaccessible" in r.stdout
    assert not banc.donnees.exists()


@pytest.mark.parametrize("reglages,attendu", [
    ({}, "empreintes vérifiées"),                                              # LC_ALL=C du banc : français
    ({"LC_ALL": "fr_CH.UTF-8"}, "empreintes vérifiées"),
    ({"LC_ALL": "en_GB.UTF-8"}, "checksums verified"),
    ({"LC_ALL": "es_ES.UTF-8"}, "checksums verified"),                        # pas de messages espagnols : anglais
    ({"LC_ALL": "", "LC_MESSAGES": "", "LANG": "pt_PT.UTF-8"}, "somas de verificação confirmadas"),
    ({"LC_ALL": "fr_FR.UTF-8", "LANGUE": "pt"}, "somas de verificação confirmadas"),     # LANGUE l'emporte
], ids=["sans_langue", "fr", "en", "es", "lang_pt", "langue_impose_pt"])
def test_langue_des_messages(banc, reglages, attendu):
    r = banc.lancer(GITHUB_TOKEN="ghp_essai", **reglages)
    assert r.returncode == 0, r.stdout + r.stderr
    assert attendu in r.stdout, r.stdout


@pytest.mark.parametrize("langue,erreur,fin", [("en", "ERROR: wrong SHA256 checksums", "=== end of diagnostic ==="),
                                              ("pt", "ERRO: somas SHA256 erradas", "=== fim do diagnóstico ===")])
def test_erreur_et_diagnostic_traduits(banc, langue, erreur, fin):
    (banc.depot / f"tronconneur-{VERSION}.tar.gz.partab").write_bytes(b"corrompu")
    r = banc.lancer(GITHUB_TOKEN="ghp_essai", LANGUE=langue)
    assert r.returncode == 1 and erreur in r.stderr and banc.restes() == []
    r = banc.lancer("diagnostic", LANGUE=langue)
    assert r.returncode == 0 and fin in r.stdout, r.stdout + r.stderr
