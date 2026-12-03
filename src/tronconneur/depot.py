"""Dépôt d'enregistrements depuis l'interface et réglages enregistrés par la page administrateur (P1.32).

Le dépôt n'écrit que dans le dossier désigné par `TRONCONNEUR_DEPOT` (dans le conteneur : un sous-dossier de la source),
un sous-dossier par lot ; il n'écrase jamais un fichier et ne supprime que son propre fichier temporaire. Les réglages
enregistrés valent pour tous les postes qui ouvrent l'outil, et non pour le seul navigateur qui les a choisis.
"""
from __future__ import annotations

import filecmp
import json
import os
import secrets
import shutil
import threading
import unicodedata
from dataclasses import asdict
from pathlib import Path

from .audio import EXTENSIONS
from .pipeline import Config
from .termes import Termes
from .sortie import ecrire_json

TAILLE_MAX = 2 * 1024 ** 3                      # par fichier
RESERVE = 500 * 1024 ** 2                       # place libre à laisser sur le disque
_verrou = threading.Lock()                      # contrôle d'existence et renommage d'un seul tenant


def dossier_depot() -> Path | None:
    d = os.environ.get("TRONCONNEUR_DEPOT")
    return Path(d).resolve() if d and os.path.isdir(d) else None


def nom_sur(nom: str, quoi: str) -> str:
    """Un seul élément de chemin, visible : ni séparateur, ni caractère de contrôle, ni point en tête."""
    nom = unicodedata.normalize("NFC", str(nom)).strip()
    if (not nom or nom.startswith(".") or "/" in nom or "\\" in nom or len(nom.encode("utf-8")) > 200
            or any(unicodedata.category(c).startswith("C") for c in nom)):
        raise ValueError(f"{quoi} refusé : {nom!r}")
    return nom


def deposer(lot: str, nom: str, flux, taille: int) -> dict:
    """Écrit `taille` octets lus de `flux` dans <dépôt>/<lot>/<nom>. Un fichier identique déjà présent est accepté sans
    effet ; un fichier différent de même nom est refusé."""
    racine = dossier_depot()
    if racine is None:
        raise ValueError("le dépôt de fichiers n'est pas disponible sur cette installation")
    lot, nom = nom_sur(lot, "nom du lot"), nom_sur(nom, "nom de fichier")
    if Path(nom).suffix.lower() not in EXTENSIONS:
        raise ValueError(f"{nom} : format non reconnu ({', '.join(sorted(EXTENSIONS))})")
    if not 0 < taille <= TAILLE_MAX:
        raise ValueError(f"{nom} : fichier vide ou de plus de {TAILLE_MAX // 1024 ** 3} Go")
    if shutil.disk_usage(racine).free - taille < RESERVE:
        raise ValueError("pas assez de place libre sur le disque des données")
    dossier = racine / lot
    if dossier.is_symlink():
        raise ValueError(f"nom du lot refusé : {lot!r} est un lien")
    dossier.mkdir(exist_ok=True)
    dest = dossier / nom
    temp = dossier / f".{secrets.token_hex(8)}.part"          # caché : l'inventaire l'ignore
    try:
        reste = taille
        with open(temp, "xb") as h:
            while reste:
                bloc = flux.read(min(reste, 1 << 20))
                if not bloc:
                    raise ValueError(f"{nom} : envoi interrompu")
                h.write(bloc)
                reste -= len(bloc)
        with _verrou:
            if dest.exists():
                if not filecmp.cmp(temp, dest, shallow=False):
                    raise ValueError(f"{nom} : un fichier différent porte déjà ce nom dans le lot {lot}")
                deja = True
            else:
                os.replace(temp, dest)
                deja = False
    finally:
        temp.unlink(missing_ok=True)
    return {"ok": True, "nom": nom, "dossier": str(dossier), "deja": deja}


def chemin_reglages() -> Path:
    if os.environ.get("TRONCONNEUR_REGLAGES"):
        return Path(os.environ["TRONCONNEUR_REGLAGES"])
    cible = os.environ.get("TRONCONNEUR_CIBLE_DEFAUT")
    if cible:                                   # conteneur : le volume des cibles, qui survit aux mises à jour
        return Path(cible).parent / ".reglages.json"
    return Path.home() / ".tronconneur_reglages.json"


def chemin_termes() -> Path:
    """Liste de termes à bannir du site (P1.38), à côté des réglages : l'administrateur la saisit dans la page, jamais un
    chemin choisi depuis le navigateur."""
    return chemin_reglages().with_name(".termes.txt")


def lire_termes() -> str:
    try:
        return chemin_termes().read_text(encoding="utf-8")
    except OSError:
        return ""


def enregistrer_termes(texte: str) -> dict:
    """Valide (terme trop court : refus avec son numéro de ligne) puis écrit la liste ; une liste vide l'efface sans supprimer
    le fichier. Rend le nombre de termes."""
    if not isinstance(texte, str):
        raise ValueError("termes : texte attendu")
    f = chemin_termes()
    f.parent.mkdir(parents=True, exist_ok=True)
    temp = f.with_name(f.name + ".nouveau")
    try:
        temp.write_text(texte, encoding="utf-8")
        n = len(Termes.lire(temp))             # ValueError avec la ligne fautive, sans toucher la liste en place
        os.replace(temp, f)
    finally:
        temp.unlink(missing_ok=True)
    return {"ok": True, "n": n}


def fichier_termes_actif() -> str:
    """Chemin de la liste du site si elle porte au moins un terme, sinon chaîne vide (aucune liste)."""
    f = chemin_termes()
    try:
        return str(f) if f.is_file() and len(Termes.lire(f)) else ""
    except ValueError:
        return ""


def _modeles_reglages() -> dict:
    d = asdict(Config(source=".", cible="."))
    del d["source"], d["cible"], d["fichier_termes"]      # la liste a son propre fichier et sa propre route
    return d | {"profil": ""}                   # le profil n'est qu'un raccourci de la page


def lire_reglages() -> dict | None:
    try:
        d = json.loads(chemin_reglages().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def enregistrer_reglages(d: dict) -> dict:
    """Ne garde que les réglages connus, après contrôle de leur type ; la validité fine est vérifiée au lancement."""
    modeles = _modeles_reglages()
    out = {}
    for cle, v in d.items():
        if cle not in modeles:
            continue
        m = modeles[cle]
        if isinstance(m, float):
            ok = isinstance(v, (int, float)) and not isinstance(v, bool) and v == v
        elif isinstance(m, list):
            ok = isinstance(v, list) and all(isinstance(x, str) for x in v)
        else:
            ok = type(v) is type(m)
        if not ok:
            raise ValueError(f"réglage {cle} : valeur refusée {v!r}")
        out[cle] = v
    f = chemin_reglages()
    f.parent.mkdir(parents=True, exist_ok=True)
    ecrire_json(f, out)
    return out
