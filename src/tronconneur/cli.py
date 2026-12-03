"""Ligne de commande : `serveur` (défaut, interface web), `run` (traitement sans interface), `redecider` (recalcul du
tri d'une cible déjà transcrite), `valider`, `modeles`."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__, catalogue


def _modeles(_a) -> int:
    print(f"Modèles attendus sous {catalogue.racine_modeles()}")
    for m in catalogue.MODELES.values():
        print(f"  [{'x' if catalogue.modele_present(m.id) else ' '}] {m.id:32} {m.pack:8} {m.licence:12} {m.libelle}")
    ok, motif = catalogue.gpu_disponible()
    print(f"Mode GPU : {'disponible' if ok else 'indisponible'} ({motif})")
    m = catalogue.materiel()
    print(f"Machine : {m['coeurs']} cœurs, {m['ram_go'] and round(m['ram_go'])} Go de mémoire, "
          f"GPU {str(round(m['vram_go'])) + ' Go' if m['vram_go'] else 'absent'} ; profil conseillé : {catalogue.profil_conseille(m)}")
    for pr in catalogue.PROFILS:
        ok, motif = catalogue.profil_disponible(pr)
        print(f"  profil {pr.id:9} {pr.libelle} : {'disponible' if ok else 'indisponible (' + motif + ')'}")
    for e in catalogue.ETAPES:
        for mode in catalogue.MODES:
            opts = catalogue.options(e, mode)
            print(f"  {e:12} {mode:8} " + " > ".join(
                o.id + ("" if catalogue.option_disponible(o)[0] else " (absent)") for o in opts))
    return 0


def _executer(cfg, threads: int, redecision: bool = False) -> int:
    from .pipeline import Etat, Pipeline
    cfg.threads = threads
    etat = Etat()
    etat.echo = lambda ligne: print(ligne, flush=True)
    try:
        man = Pipeline(cfg, etat, redecision=redecision).executer()
    except Exception as e:
        print(f"échec : {e}", file=sys.stderr)
        return 1
    s = etat.instantane()
    n_anon = sum(t["statut"] == "anonymise" for t in man["troncons"])
    print(f"terminé en {s['ecoule_s']} s : {len(man['troncons'])} tronçons dans {cfg.cible}, {n_anon} anonymisés à valider")
    return 0


def _run(a) -> int:
    from .pipeline import Config
    pr = None
    if a.profil:
        pr = catalogue.PROFILS_PAR_ID[catalogue.profil_conseille() if a.profil == "auto" else a.profil]
        ok, motif = catalogue.profil_disponible(pr)
        if not ok:
            print(f"échec : profil {pr.id} indisponible ({motif})", file=sys.stderr)
            return 1
        print(f"profil {pr.id} : {pr.libelle}", flush=True)
        if a.mode and a.mode != pr.mode:                              # --mode explicite contraire au profil
            print(f"échec : --mode {a.mode} contredit le profil {pr.id} ({pr.mode})", file=sys.stderr)
            return 1
    cfg = Config(source=a.source, cible=a.cible, mode=pr.mode if pr else (a.mode or "portable"), decoupage=a.decoupage,
                 langues=a.langues.split(",") if a.langues else Config.__dataclass_fields__["langues"].default_factory(),
                 lid_par_troncon=a.lid_par_troncon, format=a.format, seuil_confiance=a.seuil_confiance,
                 beam_size=a.beam_size if a.beam_size is not None else (pr.beam_size if pr else 5),
                 fichier_termes=a.termes)
    if a.duree_min is not None:
        cfg.duree_min_s = a.duree_min
    for etape in ("lid", "vad", "diarisation", "asr", "identifiants"):
        v = getattr(a, etape)
        if v:
            setattr(cfg, etape, v)
        elif pr and etape in pr.options:
            setattr(cfg, etape, pr.options[etape])
        else:
            dispo = [o for o in catalogue.options(etape, a.mode) if catalogue.option_disponible(o)[0]]
            if dispo:
                setattr(cfg, etape, dispo[0].id)
    if a.categories:
        cfg.categories = a.categories.split(",")
    return _executer(cfg, a.threads)


TERMES_AIDE = ("fichier texte de termes à bannir propres au site (un par ligne, # pour un commentaire) : tout tronçon qui en "
               "contient un, même déformé par la transcription, est écarté")


def categories_masquees(categories) -> list[str]:
    """Catégories du DEFAUT de l'outil courant absentes de `categories` (celles figées au manifeste d'une cible) : une cible
    traitée avant l'ajout d'une catégorie au DEFAUT (« maladie », décision 4) les ignorerait en silence à chaque redécision
    (cas SDIS 01 du 2026-11-25 : 150 retenus au lieu de 142, P1.29)."""
    from .identifiants import DEFAUT
    return [c for c in DEFAUT if c not in categories]


def _redecider(a) -> int:
    """Recalcule le tri d'une cible déjà transcrite avec le détecteur courant et, au choix, d'autres réglages de tri ;
    déplace les tronçons dont le statut change, révoque les validations devenues indéfendables. Aucune retranscription."""
    from .pipeline import Config
    try:
        cfg = Config.depuis_manifeste(a.cible)
    except (OSError, KeyError, ValueError) as e:
        print(f"échec : cible sans manifeste lisible ({e})", file=sys.stderr)
        return 1
    if a.identifiants:
        cfg.identifiants = a.identifiants
    if a.categories:
        cfg.categories = a.categories.split(",")
    elif a.defaut:
        cfg.categories = cfg.categories + categories_masquees(cfg.categories)
    manquantes = categories_masquees(cfg.categories)
    if manquantes:
        print(f"avertissement : les catégories par défaut de cette version de l'outil absentes de la cible ne seront PAS "
              f"détectées : {', '.join(manquantes)} ; `--defaut` les ajoute à celles du manifeste, `--categories` fixe la liste",
              file=sys.stderr)
    if a.seuil_confiance is not None:
        cfg.seuil_confiance = a.seuil_confiance
    if a.duree_min is not None:
        cfg.duree_min_s = a.duree_min
    if a.termes:
        cfg.fichier_termes = str(Path(a.termes).expanduser().resolve())
    elif a.sans_termes:
        cfg.fichier_termes = ""
    return _executer(cfg, a.threads, redecision=True)


def _consolider(a) -> int:
    """Produit `<cible>/consolide/` : les tronçons VALIDÉS refusionnés en enregistrements plus longs, recoupés dans l'appel
    d'origine (voir `consolidation.py`)."""
    from .consolidation import consolider
    try:
        b = consolider(a.cible, ecart_max_s=a.ecart_max, duree_max_s=a.duree_max, threads=a.threads)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        print(f"échec : {e}", file=sys.stderr)
        return 1
    print(f"{b['n_troncons_valides']} tronçons validés -> {b['n_enregistrements']} enregistrements "
          f"({b['n_fusionnes']} fusionnés), refus : {b['refus']}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tronconneur", description=f"Tronçonneur d'appels d'urgence {__version__}")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("serveur", help="ouvrir l'interface dans le navigateur (défaut)")
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--sans-navigateur", action="store_true")
    s.add_argument("--ecoute", default=os.environ.get("TRONCONNEUR_ECOUTE", "127.0.0.1"),
                   help="adresse d'écoute (0.0.0.0 pour un conteneur ou un serveur joint depuis d'autres postes)")
    s.add_argument("--hotes", default=os.environ.get("TRONCONNEUR_HOTES", ""),
                   help="noms sous lesquels le serveur est joint, séparés par des virgules (« * » : tous)")
    s.add_argument("--jeton", default=os.environ.get("TRONCONNEUR_JETON") or None,
                   help="jeton d'accès fixe (défaut : tiré au hasard à chaque lancement)")
    v = sub.add_parser("valider", help="rouvrir la page de validation d'une cible déjà traitée")
    v.add_argument("cible")
    v.add_argument("--port", type=int, default=0)
    sub.add_parser("modeles", help="lister les modèles présents et les options par étape")
    r = sub.add_parser("run", help="traiter un répertoire sans interface")
    r.add_argument("--source", required=True)
    r.add_argument("--cible", required=True)
    r.add_argument("--profil", choices=["auto", *catalogue.PROFILS_PAR_ID], default=None,
                   help="profil de machine : réglages par étape selon la puissance (auto : le plus fort que la machine tient) ; "
                        "les options données à part l'emportent")
    r.add_argument("--mode", choices=catalogue.MODES, default=None, help="portable (défaut) ou gpu")
    r.add_argument("--decoupage", choices=["vad", "diarisation", "les_deux"], default="vad")
    for e in ("lid", "vad", "diarisation", "asr", "identifiants"):
        r.add_argument(f"--{e}", default=None, help="identifiant d'option (voir `tronconneur modeles`)")
    r.add_argument("--langues", default="", help="codes séparés par des virgules (défaut : les huit)")
    r.add_argument("--categories", default="", help="catégories d'identifiants séparées par des virgules")
    r.add_argument("--lid-par-troncon", action="store_true")
    r.add_argument("--format", choices=["source", "wav", "mp3"], default="source")
    r.add_argument("--duree-min", type=float, default=None, help="durée minimale (s) d'un tronçon retenu pour l'écoute (défaut 3, 0 = tous)")
    r.add_argument("--seuil-confiance", type=float, default=0.55, help="confiance ASR minimale d'un tronçon anonymisé")
    r.add_argument("--beam-size", type=int, default=None, help="faisceau de décodage Whisper : 5 qualité (défaut), 1 rapide")
    r.add_argument("--termes", default="", help=TERMES_AIDE)
    r.add_argument("--threads", type=int, default=0)
    c = sub.add_parser("consolider", help="refusionner les tronçons validés voisins en enregistrements plus longs (consolide/)")
    c.add_argument("cible")
    c.add_argument("--ecart-max", type=float, default=2.0, help="écart maximal sans parole entre deux tronçons joints (s)")
    c.add_argument("--duree-max", type=float, default=30.0, help="durée maximale d'un enregistrement (s) ; 0 = sans limite")
    c.add_argument("--threads", type=int, default=0)
    d = sub.add_parser("redecider", help="recalculer le tri d'une cible déjà transcrite, sans retranscrire")
    d.add_argument("cible")
    d.add_argument("--identifiants", default=None, help="autre option de détection (voir `tronconneur modeles`)")
    d.add_argument("--categories", default="", help="autres catégories, séparées par des virgules")
    d.add_argument("--defaut", action="store_true",
                   help="ajouter aux catégories du manifeste celles du défaut de l'outil qui y manquent (sans effet avec --categories)")
    d.add_argument("--seuil-confiance", type=float, default=None)
    d.add_argument("--duree-min", type=float, default=None,
                   help="durée minimale (s) d'écoute ; par défaut celle du manifeste, ou 3 pour une cible antérieure au filtre (0 = tous)")
    d.add_argument("--termes", default="", help=TERMES_AIDE)
    d.add_argument("--sans-termes", action="store_true", help="retirer la liste de termes enregistrée au manifeste de la cible")
    d.add_argument("--threads", type=int, default=0)
    a = ap.parse_args(argv)
    if a.cmd == "modeles":
        return _modeles(a)
    if a.cmd == "run":
        return _run(a)
    if a.cmd == "redecider":
        return _redecider(a)
    if a.cmd == "consolider":
        return _consolider(a)
    from .serveur import servir
    if a.cmd == "valider":
        servir(port=a.port, page="validation.html", cible=a.cible)
    else:
        servir(port=getattr(a, "port", 0), ouvrir=not getattr(a, "sans_navigateur", False),
               jeton=getattr(a, "jeton", None), ecoute=getattr(a, "ecoute", "127.0.0.1"),
               hotes=tuple(h for h in getattr(a, "hotes", "").split(",") if h))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
