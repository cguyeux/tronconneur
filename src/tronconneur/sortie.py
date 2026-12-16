"""Répertoire cible : nommage des tronçons, manifeste, README de correspondance, validation humaine.

Arborescence :
  <cible>/README.md, manifeste.json, validation.jsonl (décisions humaines et révocations par l'outil, une ligne chacune)
  <cible>/<langue>/anonymise/      tronçons jugés sans identifiant par l'outil, en attente d'écoute
  <cible>/<langue>/non_anonymise/  tronçons écartés par l'outil (motif dans le manifeste)
  <cible>/<langue>/rejete/         tronçons invalidés à l'écoute
  <cible>/final/<langue>/          tronçons validés à l'écoute, et un README SANS chemin source
  <cible>/.travail/                résultats intermédiaires (sensibles)
La table de liaison entre fichiers source et tronçons reste hors de `final/`, qui est la seule partie destinée à sortir.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import unicodedata
from datetime import datetime
from pathlib import Path

from .langues import libelle
from .textes import Texte

VERSION_MANIFESTE = 1
_VERROU = threading.RLock()
STATUTS = ("anonymise", "non_anonymise", "rejete")
# Classes d'écart repêchables sous double écoute (P1.33) : A aucune entité, B une seule entité « personne ».
CLASSES_REPECHABLES = ("A", "B")


def nom_troncon(x: int, y: int) -> str:
    return unicodedata.normalize("NFC", f"tronçon_{x}_{y}")


def maintenant() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def ecrire_json(chemin: Path, obj) -> None:
    tmp = chemin.with_name(chemin.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, chemin)


def lire_manifeste(cible: Path) -> dict:
    return json.loads((Path(cible) / "manifeste.json").read_text(encoding="utf-8"))


def dossier_troncon(cible: Path, t: dict) -> Path:
    """Emplacement courant d'un tronçon : il « bascule » (déplacement, jamais copie ni suppression) selon la décision."""
    v = t.get("validation")
    if v == "valide":
        return Path(cible) / "final" / t["langue"]
    if v == "invalide":
        return Path(cible) / t["langue"] / "rejete"
    return Path(cible) / t["langue"] / t["statut"]


def relatif_troncon(t: dict) -> str:
    v = t.get("validation")
    d = f"final/{t['langue']}" if v == "valide" else f"{t['langue']}/{'rejete' if v == 'invalide' else t['statut']}"
    return f"{d}/{t['nom']}.{t['ext']}"


def chemin_troncon(cible: Path, t: dict, ext: str | None = None) -> Path:
    return dossier_troncon(cible, t) / (t["nom"] + "." + (ext or t["ext"]))


def dossiers_possibles(cible: Path, t: dict) -> list[Path]:
    """Les quatre dossiers où le fichier d'un tronçon peut se trouver, selon son statut et sa validation."""
    c, lang = Path(cible), t["langue"]
    return [c / lang / "anonymise", c / lang / "non_anonymise", c / lang / "rejete", c / "final" / lang]


def localiser_troncon(cible: Path, t: dict) -> Path | None:
    """Dossier où se trouve ACTUELLEMENT l'audio du tronçon, quel que soit ce que le manifeste en dit ; None s'il n'a
    jamais été extrait. Sert à la re-décision : un tronçon dont le statut change est déplacé, jamais réextrait."""
    nom = f"{t['nom']}.{t['ext']}"
    for d in dossiers_possibles(cible, t):
        if (d / nom).exists():
            return d
    return None


def deplacer_troncon(src: Path, dest: Path, t: dict) -> None:
    """Déplace l'audio et le transcrit d'un tronçon d'un dossier à l'autre (jamais de copie ni de suppression)."""
    if src == dest:
        return
    dest.mkdir(parents=True, exist_ok=True)
    for f in (t["nom"] + "." + t["ext"], t["nom"] + ".txt"):
        if (src / f).exists():
            shutil.move(str(src / f), str(dest / f))


def journaliser_validation(cible: Path, nom: str, decision: str, auteur: str = "", **extra) -> None:
    """Une ligne par événement dans `validation.jsonl` : décisions humaines et révocations par l'outil."""
    with open(Path(cible) / "validation.jsonl", "a", encoding="utf-8") as j:
        j.write(json.dumps({"date": maintenant(), "troncon": nom, "decision": decision, "auteur": auteur} | extra,
                           ensure_ascii=False) + "\n")


def _fmt_duree(s: float) -> str:
    s = int(round(s))
    return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


def ecrire_readme(cible: Path, man: dict) -> None:
    cible = Path(cible)
    tr = man["troncons"]
    cfg = man.get("config", {})
    L = [f"# Tronçons d'appels — {cible.name}", "",
         f"Produit par tronconneur {man.get('outil', '')} le {man.get('cree', '')}, mis à jour le {maintenant()}.", "",
         "**Données sensibles.** Ce répertoire contient la table de liaison entre les enregistrements d'origine et leurs "
         "tronçons, ainsi que des tronçons NON anonymisés. Seul le répertoire `final/` (tronçons validés à l'écoute) est "
         "destiné à sortir ; il ne contient aucun chemin source.", "",
         "## Réglages", "",
         f"- mode : {cfg.get('mode')} ; découpage : {cfg.get('decoupage')}",
         f"- identification de langue : {cfg.get('lid')} ; langues retenues : {', '.join(cfg.get('langues', []))}",
         f"- VAD : {cfg.get('vad')} ; diarisation : {cfg.get('diarisation')} ; transcription : {cfg.get('asr')}",
         f"- identifiants : {cfg.get('identifiants')} ; catégories : {', '.join(cfg.get('categories', []))}",
         f"- seuil de confiance ASR : {cfg.get('seuil_confiance')}", "",
         "## Correspondance entre fichiers source et tronçons", "",
         "Chaque tronçon s'appelle `tronçon_x_y`, où `x` est l'identifiant du fichier source ci-dessous et `y` le rang "
         "du tronçon dans ce fichier.", "",
         "| x | fichier source | sha256 | durée | langue (confiance) | tronçons | anonymisés | non anonymisés | validés | rejetés |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for s in man["sources"]:
        mine = [t for t in tr if t["x"] == s["x"]]
        nb = lambda f: sum(1 for t in mine if f(t))  # noqa: E731
        lang = s.get("langue", "?")
        conf = s.get("langue_info", {}).get("confiance")
        doubl = f" (doublons : {', '.join(s['doublons'])})" if s.get("doublons") else ""
        L.append(f"| {s['x']} | `{s['relatif']}`{doubl} | {s['sha256'][:12]} | {_fmt_duree(s.get('duree_s', 0))} | "
                 f"{lang} ({conf if conf is not None else '-'}) | {len(mine)} | "
                 f"{nb(lambda t: t['statut'] == 'anonymise')} | {nb(lambda t: t['statut'] == 'non_anonymise')} | "
                 f"{nb(lambda t: t.get('validation') == 'valide')} | {nb(lambda t: t.get('validation') == 'invalide')} |")
    L += ["", "## Tronçons", "",
          "| fichier | x | y | début (s) | fin (s) | locuteur | langue | statut | motifs | validation |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for t in tr:
        L.append(f"| `{relatif_troncon(t)}` "
                 f"| {t['x']} | {t['y']} | {t['debut']:.2f} | {t['fin']:.2f} | "
                 f"{'' if t.get('locuteur') is None else t['locuteur']} | {t['langue']} | {t['statut']} | "
                 f"{', '.join(t.get('motifs', []))} | {t.get('validation') or ''}{' (repêché)' if t.get('repeche') else ''} |")
    (cible / "README.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    ecrire_readme_final(cible, man)


def ecrire_readme_final(cible: Path, man: dict) -> None:
    valides = [t for t in man["troncons"] if t.get("validation") == "valide"]
    d = Path(cible) / "final"
    if not valides and not d.exists():
        return
    d.mkdir(exist_ok=True)
    L = ["# Tronçons anonymisés et validés à l'écoute", "",
         f"Mis à jour le {maintenant()}. {len(valides)} tronçons, "
         f"{_fmt_duree(sum(t['fin'] - t['debut'] for t in valides))} au total.", "",
         "Chaque tronçon a été jugé sans identifiant par un détecteur automatique, puis écouté et validé par une personne ; un tronçon que le détecteur avait écarté (sans entité ou avec une seule entité « personne ») n'y figure que si deux personnes distinctes l'ont jugé sans identifiant. "
         "L'anonymisation ne peut pas être garantie à 100 %. Les tronçons d'un même appel partagent le même `x`.", ""]
    for lang in sorted({t["langue"] for t in valides}):
        lt = [t for t in valides if t["langue"] == lang]
        L += [f"## {libelle(lang)} ({lang}) — {len(lt)} tronçons", "", "| fichier | durée (s) | transcription |", "|---|---|---|"]
        for t in lt:
            L.append(f"| `{lang}/{t['nom']}.{t['ext']}` | {t['fin'] - t['debut']:.1f} | {t['texte'].replace('|', '/')} |")
        L.append("")
    (d / "README.md").write_text("\n".join(L).rstrip("\n") + "\n", encoding="utf-8")


# Motifs d'une invalidation : le « pourquoi » que l'écoute ne gardait pas (P1.22). Vocabulaire fixe, pour des comptes par
# type d'identifiant sans relire un seul texte ; « transcription » et « sans_parole » distinguent une fuite d'une erreur.
MOTIFS_INVALIDATION = {
    "nom": "nom ou prénom", "adresse": "adresse, lieu nommé", "telephone": "numéro de téléphone ou autre numéro",
    "age": "âge", "date": "date, date de naissance", "sante": "donnée de santé nominative",
    "autre_identifiant": "autre identifiant", "transcription": "transcription fausse, audio sans fuite",
    "sans_parole": "pas de parole", "autre": "autre raison",
}


def appliquer_decision(cible: Path, nom: str, decision: str, auteur: str = "") -> dict:
    """`valide` : le tronçon et son transcrit basculent dans final/<langue>/ ; `invalide` : dans <langue>/rejete/ ;
    `annuler` : retour dans <langue>/anonymise/. Déplacements seulement, idempotent. Seuls les tronçons jugés
    anonymisés par l'outil se valident."""
    if decision not in ("valide", "invalide", "annuler"):
        raise ValueError(Texte("srv.decision_inconnue", "décision inconnue : {decision}", decision=decision))
    cible = Path(cible)
    with _VERROU:
        man = lire_manifeste(cible)
        t = next((t for t in man["troncons"] if t["nom"] == nom), None)
        if t is None:
            raise KeyError(Texte("srv.troncon_inconnu", "tronçon inconnu : {nom}", nom=nom))
        if t["statut"] != "anonymise":
            raise ValueError(Texte("srv.valider_ecarte", "seuls les tronçons jugés anonymisés se valident"))
        nouveau = None if decision == "annuler" else decision
        if t.get("validation") == nouveau:
            return t
        src = localiser_troncon(cible, t) or dossier_troncon(cible, t)
        t["validation"] = nouveau
        if nouveau != "invalide":
            t.pop("motif_invalidation", None)
        deplacer_troncon(src, dossier_troncon(cible, t), t)
        t["valide_le"] = maintenant() if nouveau else None
        ecrire_json(cible / "manifeste.json", man)
        journaliser_validation(cible, nom, decision, auteur)
        ecrire_readme(cible, man)
        return t


def appliquer_controle(cible: Path, nom: str, decision: str, motif: str = "", auteur: str = "") -> dict:
    """Écoute de CONTRÔLE d'un tronçon ÉCARTÉ par l'outil (P1.24) : `sans_identifiant` (écarté à tort) ou `avec_identifiant`
    (écarté à raison), `annuler` l'efface. Contrairement à `appliquer_decision`, aucun fichier ne bouge et le statut reste
    « non anonymisé » : un tronçon écarté ne peut jamais entrer dans le corpus par cette voie. La décision va dans la clé
    `controle` du manifeste et dans `controle.jsonl`. `motif` (vocabulaire de MOTIFS_INVALIDATION) ne vaut que pour
    `avec_identifiant`."""
    if decision not in ("sans_identifiant", "avec_identifiant", "annuler"):
        raise ValueError(Texte("srv.controle_inconnu", "décision de contrôle inconnue : {decision}", decision=decision))
    if motif and (decision != "avec_identifiant" or motif not in MOTIFS_INVALIDATION):
        raise ValueError(Texte("srv.controle_motif", "motif de contrôle inconnu, ou sans objet hors « avec_identifiant »"))
    cible = Path(cible)
    with _VERROU:
        man = lire_manifeste(cible)
        t = next((t for t in man["troncons"] if t["nom"] == nom), None)
        if t is None:
            raise KeyError(Texte("srv.troncon_inconnu", "tronçon inconnu : {nom}", nom=nom))
        if t["statut"] == "anonymise":
            raise ValueError(Texte("srv.controle_retenu", "un tronçon retenu se valide ; le contrôle ne vaut que pour un tronçon écarté"))
        if decision == "annuler":
            t.pop("controle", None)
            t.pop("motif_controle", None)
        else:
            t["controle"] = decision
            if motif:
                t["motif_controle"] = motif
            else:
                t.pop("motif_controle", None)
        ecrire_json(cible / "manifeste.json", man)
        with open(cible / "controle.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"date": maintenant(), "troncon": nom, "decision": decision, "auteur": auteur,
                                **({"motif": motif} if motif else {})}, ensure_ascii=False) + "\n")
        return t


def _cle_auteur(auteur: str) -> str:
    return " ".join((auteur or "").split()).casefold()


def repeche_acquis(votes: dict | None) -> bool:
    """Double écoute acquise : au moins deux auteurs distincts ont jugé le tronçon « sans identifiant » et aucun
    « avec identifiant » (un seul avis contraire suffit à le maintenir écarté)."""
    v = [x["decision"] for x in (votes or {}).values()]
    return v.count("sans_identifiant") >= 2 and "avec_identifiant" not in v


def appliquer_repechage(cible: Path, nom: str, decision: str, auteur: str) -> dict:
    """Repêchage d'un tronçon ÉCARTÉ de classe A ou B (P1.33, demande 4 de Rawi Hamdan) par DOUBLE ÉCOUTE : chaque écouteur
    pose `sans_identifiant` ou `avec_identifiant` (ou `annuler` son propre avis), les avis vont dans la clé `repechage`
    du manifeste (un par auteur) et dans `repechage.jsonl`. Dès que deux auteurs distincts disent « sans identifiant »
    et qu'aucun ne dit le contraire, le tronçon bascule dans final/<langue>/ (`repeche: true`, `validation: valide`, statut
    inchangé : l'outil l'a jugé écarté). Tout avis contraire ou retrait qui défait l'acquis le ramène dans non_anonymise/.
    Déplacements seulement, réversible. Les classes C (règle) et D (plusieurs entités) ne se repêchent pas ; un tronçon
    retenu se valide par `appliquer_decision`. L'auteur est obligatoire : sans lui, pas de deuxième oreille."""
    if decision not in ("sans_identifiant", "avec_identifiant", "annuler"):
        raise ValueError(Texte("srv.repechage_inconnu", "décision de repêchage inconnue : {decision}", decision=decision))
    cle = _cle_auteur(auteur)
    if not cle:
        raise ValueError(Texte("srv.repechage_nom", "le repêchage exige le nom de l'écouteur : deux écouteurs distincts sont nécessaires"))
    cible = Path(cible)
    with _VERROU:
        man = lire_manifeste(cible)
        t = next((t for t in man["troncons"] if t["nom"] == nom), None)
        if t is None:
            raise KeyError(Texte("srv.troncon_inconnu", "tronçon inconnu : {nom}", nom=nom))
        if t["statut"] == "anonymise":
            raise ValueError(Texte("srv.repechage_retenu", "un tronçon retenu se valide ; le repêchage ne vaut que pour un tronçon écarté"))
        if t.get("classe_ecart") not in CLASSES_REPECHABLES:
            raise ValueError(Texte("srv.repechage_classe",
                                   "seuls les tronçons écartés sans entité (A) ou avec une seule entité « personne » (B) se repêchent"))
        votes = t.setdefault("repechage", {})
        if decision == "annuler":
            votes.pop(cle, None)
        else:
            votes[cle] = {"auteur": " ".join(auteur.split()), "decision": decision, "date": maintenant()}
        if not votes:
            t.pop("repechage")
        avant = bool(t.get("repeche"))
        apres = repeche_acquis(t.get("repechage"))
        if avant != apres:
            src = localiser_troncon(cible, t) or dossier_troncon(cible, t)
            t["repeche"] = apres
            t["validation"] = "valide" if apres else None
            t["valide_le"] = maintenant() if apres else None
            if not apres:
                t.pop("repeche")
            deplacer_troncon(src, dossier_troncon(cible, t), t)
            journaliser_validation(cible, nom, "valide" if apres else "annuler", "repechage", repeche=apres)
        ecrire_json(cible / "manifeste.json", man)
        with open(cible / "repechage.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"date": maintenant(), "troncon": nom, "decision": decision, "auteur": auteur,
                                "repeche": apres}, ensure_ascii=False) + "\n")
        if avant != apres:
            ecrire_readme(cible, man)
        return t


def poser_motif(cible: Path, nom: str, motif: str, auteur: str = "") -> dict:
    """Motif d'un tronçon invalidé (clé `motif_invalidation` du manifeste, ligne `motif` dans `validation.jsonl`).
    `""` l'efface. Un tronçon non invalidé n'en reçoit pas."""
    if motif and motif not in MOTIFS_INVALIDATION:
        raise ValueError(Texte("srv.motif_inconnu", "motif inconnu : {motif}", motif=motif))
    cible = Path(cible)
    with _VERROU:
        man = lire_manifeste(cible)
        t = next((t for t in man["troncons"] if t["nom"] == nom), None)
        if t is None:
            raise KeyError(Texte("srv.troncon_inconnu", "tronçon inconnu : {nom}", nom=nom))
        if t.get("validation") != "invalide":
            raise ValueError(Texte("srv.motif_non_invalide", "seul un tronçon invalidé reçoit un motif"))
        if (t.get("motif_invalidation") or "") == motif:
            return t
        if motif:
            t["motif_invalidation"] = motif
        else:
            t.pop("motif_invalidation", None)
        ecrire_json(cible / "manifeste.json", man)
        journaliser_validation(cible, nom, "invalide", auteur, motif=motif)
        return t
