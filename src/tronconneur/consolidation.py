"""Corpus consolidé : des enregistrements plus longs, recoupés dans l'appel d'ORIGINE.

Quand un appel est découpé en A, B, C, D, E, F et que C est écarté (identifiant, validation refusée, confiance basse…),
le corpus validé garde A, B, D, E, F, tous courts. La consolidation refusionne les tronçons validés CONSÉCUTIFS (A+B d'une
part, D+E+F d'autre part) en recoupant l'audio de la source de la première à la dernière borne, au lieu de recoller les
fichiers : on garde le silence naturel entre eux et l'on évite les raccords (clics, ruptures de fond sonore) auxquels un
modèle pourrait être sensible.

Garde-fous, parce que l'audio entre deux tronçons n'a jamais été transcrit ni trié (le découpage écarte les fragments de
moins de 0,6 s sans conserver leur position) :
1. deux tronçons ne se joignent que s'ils sont consécutifs dans l'appel (aucun tronçon écarté entre eux), de même langue,
   tous deux validés à l'écoute ;
2. l'écart entre eux ne dépasse pas `ecart_max_s`, et la probabilité de parole MAXIMALE de Silero dans l'écart reste sous
   `seuil_parole` (le seuil du filtre « sans parole » de la décision 5) : sinon il pourrait cacher un mot non trié ;
3. l'enregistrement joint ne dépasse pas `duree_max_s` (30 s, la fenêtre de Whisper ; 0 = sans limite) ;
4. le détecteur d'identifiants est rejoué sur le TEXTE JOINT : une entité à cheval sur la jointure (« 12 rue » | « de la
   Paix »), invisible tronçon par tronçon, interdit la jonction et est signalée.
Le corpus consolidé est un produit dérivé, recalculé en entier à chaque passe ; l'ancien est mis de côté sous
`.travail/consolide.<date>` (jamais supprimé). Il ne contient aucun chemin de la source.
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np

from . import audio
from .identifiants import SEUIL_PAROLE
from .langues import libelle
from .sortie import ecrire_json, lire_manifeste, maintenant
from .textes import Texte

ECART_MAX_S = 2.0
DUREE_MAX_S = 30.0


def groupes_candidats(troncons: list[dict], *, ecart_max_s: float = ECART_MAX_S, duree_max_s: float = DUREE_MAX_S,
                      ecart_ok=None) -> list[list[dict]]:
    """Partition des tronçons VALIDÉS d'UN appel (triés par y) en suites jointives. `ecart_ok(a, b)` (facultatif) dit si
    l'écart entre a et b est sans parole ; il n'est interrogé que pour un écart non nul. Logique pure, sans modèle."""
    groupes: list[list[dict]] = []
    for t in sorted(troncons, key=lambda t: t["y"]):
        if t.get("validation") != "valide":
            continue
        g = groupes[-1] if groupes else None
        if g is not None:
            p = g[-1]
            ecart = t["debut"] - p["fin"]
            joint = (t["y"] == p["y"] + 1 and t["langue"] == p["langue"]
                     and ecart <= ecart_max_s
                     and (duree_max_s <= 0 or t["fin"] - g[0]["debut"] <= duree_max_s)
                     and (ecart <= 0.032 or ecart_ok is None or ecart_ok(p, t)))
            if joint:
                g.append(t)
                continue
        groupes.append([t])
    return groupes


def _detecteur(cfg):
    from . import catalogue
    from .catalogue import OPTIONS_PAR_ID, chemin_modele
    from .identifiants import Detecteur
    from .pipeline import _ort_providers, _threads
    o = OPTIONS_PAR_ID[cfg.identifiants]
    ok, motif = catalogue.option_disponible(o)
    if not ok:
        raise RuntimeError(Texte("srv.conso.detecteur", "détecteur d'identifiants indisponible pour la redétection : {motif}", motif=motif))
    dossiers = {("gliner" if mid.startswith("gliner") else "xlmr"): chemin_modele(mid) for mid in o.modeles}
    return Detecteur(o.params["detecteurs"], cfg.categories, dossiers, threads=_threads(cfg),
                     providers=_ort_providers(cfg.mode))


def _silero(cfg):
    from . import catalogue
    from .catalogue import chemin_modele
    from .pipeline import MODELE_PAROLE, _threads
    from .vad import SileroVAD
    if not catalogue.modele_present(MODELE_PAROLE):
        raise RuntimeError(Texte("srv.conso.parole", "modèle {modele} absent : la parole dans les écarts ne peut pas être contrôlée",
                                 modele=MODELE_PAROLE))
    return SileroVAD(chemin_modele(MODELE_PAROLE), rate=16000, threads=_threads(cfg))


def consolider(cible: str | Path, *, ecart_max_s: float = ECART_MAX_S, duree_max_s: float = DUREE_MAX_S,
               seuil_parole: float | None = None, threads: int = 0, journal=print, vad=None, detecteur=None) -> dict:
    """Écrit `<cible>/consolide/<langue>/segment_<x>_<n>.<ext>` + `.txt`, `manifeste.json` et `README.md`. `vad` et
    `detecteur` s'injectent pour les tests ; sinon ils se chargent d'après la configuration de la cible."""
    from .pipeline import Config
    cible = Path(cible)
    man = lire_manifeste(cible)
    cfg = Config.depuis_manifeste(cible)
    cfg.threads = threads or cfg.threads
    seuil = SEUIL_PAROLE if seuil_parole is None else seuil_parole
    sources = {s["x"]: s for s in man["sources"] if not s.get("erreur")}
    valides = [t for t in man["troncons"] if t.get("validation") == "valide"]
    if not valides:
        raise ValueError(Texte("srv.conso.rien",
                               "aucun tronçon validé à l'écoute : rien à consolider (valider d'abord, `tronconneur valider`)"))
    vad = vad or _silero(cfg)
    detecteur = detecteur or _detecteur(cfg)
    out = cible / "consolide"
    if out.exists():
        cote = cible / ".travail" / f"consolide.{time.strftime('%Y%m%d-%H%M%S')}"
        out.rename(cote)
        journal(Texte("srv.log.conso_cote", "corpus consolidé précédent mis de côté : {chemin}", chemin=cote.relative_to(cible)))
    resultat, refus, frontieres = [], {"ecart_parole": 0, "frontiere_entite": 0}, []
    for x in sorted({t["x"] for t in valides}):
        src = sources.get(x)
        if src is None:
            raise ValueError(Texte("srv.conso.source", "source de l'appel {x} introuvable dans le manifeste", x=x))
        x16, _ = audio.charger(src["chemin"])
        xn, sr = audio.charger(src["chemin"], None)

        def ecart_ok(a, b, x16=x16):
            seg = x16[int(a["fin"] * audio.SR): int(b["debut"] * audio.SR)]
            if len(seg) == 0:
                return True
            if max(vad.probas(seg)) < seuil:
                return True
            refus["ecart_parole"] += 1
            return False

        gs = groupes_candidats([t for t in man["troncons"] if t["x"] == x], ecart_max_s=ecart_max_s,
                               duree_max_s=duree_max_s, ecart_ok=ecart_ok)
        # redétection sur le texte joint : un groupe qui fait apparaître une entité est défait en tronçons seuls
        finaux: list[list[dict]] = []
        for g in gs:
            if len(g) > 1:
                texte = " ".join(t["texte"] for t in g)
                ents = detecteur.detecter(texte)
                if ents:
                    refus["frontiere_entite"] += 1
                    frontieres.append({"x": x, "troncons": [t["nom"] for t in g],
                                       "entites": [{"categorie": e.categorie, "texte": e.texte, "score": e.score}
                                                   for e in ents]})
                    finaux += [[t] for t in g]
                    continue
            finaux.append(g)
        for n, g in enumerate(finaux, start=1):
            debut, fin = g[0]["debut"], g[-1]["fin"]
            nom = f"segment_{x}_{n}"
            ext = g[0]["ext"]
            d = out / g[0]["langue"]
            d.mkdir(parents=True, exist_ok=True)
            audio.ecrire(d / f"{nom}.{ext}", xn[int(debut * sr): int(fin * sr)], sr)
            texte = " ".join(t["texte"] for t in g)
            (d / f"{nom}.txt").write_text(texte + "\n", encoding="utf-8")
            resultat.append({"nom": nom, "x": x, "langue": g[0]["langue"], "ext": ext, "debut": debut, "fin": fin,
                             "duree_s": round(fin - debut, 2), "troncons": [t["nom"] for t in g], "texte": texte,
                             "ecarts_s": [round(b["debut"] - a["fin"], 2) for a, b in zip(g, g[1:])]})
        journal(Texte("srv.log.conso_appel", "appel {x} : {n} tronçons validés -> {k} enregistrements", x=x,
                      n=sum(len(g) for g in finaux), k=len(finaux)))
    duree_av = sum(t["fin"] - t["debut"] for t in valides)
    bilan = {"cree": maintenant(), "outil_version": man.get("outil"), "ecart_max_s": ecart_max_s,
             "duree_max_s": duree_max_s, "seuil_parole": seuil, "n_troncons_valides": len(valides),
             "n_enregistrements": len(resultat), "n_fusionnes": sum(len(r["troncons"]) > 1 for r in resultat),
             "refus": refus, "frontieres_suspectes": frontieres, "duree_troncons_s": round(duree_av, 1),
             "duree_enregistrements_s": round(sum(r["duree_s"] for r in resultat), 1)}
    ecrire_json(out / "manifeste.json", {**bilan, "enregistrements": resultat})
    _readme(out, bilan, resultat)
    return bilan


def _fmt(s: float) -> str:
    return f"{int(s // 60)} min {int(s % 60):02d} s"


def _readme(out: Path, b: dict, res: list[dict]) -> None:
    n = len(res)
    moy = b["duree_enregistrements_s"] / n if n else 0
    L = ["# Enregistrements consolidés", "",
         f"Produit le {b['cree']}. {b['n_troncons_valides']} tronçons validés à l'écoute regroupés en {n} enregistrements "
         f"({b['n_fusionnes']} issus d'une fusion), durée moyenne {moy:.1f} s.", "",
         "Chaque enregistrement est recoupé dans l'appel d'origine, du début du premier au bout du dernier tronçon "
         "qu'il regroupe, sans recollage : le silence entre les tronçons est celui de l'appel. Deux tronçons ne sont "
         f"joints que s'ils se suivent dans l'appel, sans tronçon écarté entre eux, avec un écart d'au plus "
         f"{b['ecart_max_s']} s sans parole détectée (probabilité de parole sous {b['seuil_parole']}), pour une durée "
         f"d'au plus {b['duree_max_s']} s, et si le détecteur d'identifiants ne trouve rien dans le texte joint. "
         "L'anonymisation ne peut pas être garantie à 100 %.", ""]
    for lang in sorted({r["langue"] for r in res}):
        lt = [r for r in res if r["langue"] == lang]
        L += [f"## {libelle(lang)} ({lang}) — {len(lt)} enregistrements", "",
              "| fichier | durée (s) | tronçons | transcription |", "|---|---|---|---|"]
        for r in lt:
            L.append(f"| `{lang}/{r['nom']}.{r['ext']}` | {r['duree_s']:.1f} | {len(r['troncons'])} | "
                     f"{r['texte'].replace('|', '/')} |")
        L.append("")
    (out / "README.md").write_text("\n".join(L).rstrip("\n") + "\n", encoding="utf-8")
