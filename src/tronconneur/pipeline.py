"""Orchestration des six étapes, lot entier par lot entier, avec progression publiée et reprise après interruption.

Chaque étape traite TOUS les fichiers avant la suivante : un seul gros modèle est chargé à la fois (Whisper reste chargé
de l'identification de langue à la transcription s'il s'agit du même), ce qui tient sous 4 Go de mémoire graphique en
mode GPU et sous quelques Go de mémoire vive en mode portable. Chaque résultat est écrit dans `<cible>/.travail/` dès
qu'il est obtenu (la transcription, de loin la plus longue, tronçon par tronçon) : relancer la même configuration sur
la même cible reprend là où le travail s'était arrêté.

Deux empreintes distinctes gouvernent la reprise. L'empreinte LOURDE (source, mode, modèles de langue, de découpage et
de transcription, langues, faisceau, format) fige ce qui a coûté des heures de calcul : la changer exige une cible
neuve. L'empreinte de DÉCISION (détecteur d'identifiants, catégories, seuil de confiance, version de la logique de
décision) ne gouverne que les étapes 5 et 6, qui coûtent des minutes : la changer sur une cible existante recalcule les
verdicts sans retranscrire, DÉPLACE les tronçons dont le statut change, et révoque toute validation humaine d'un tronçon
que l'outil juge désormais non anonymisé (il quitte `final/`, l'événement est journalisé).
"""
from __future__ import annotations

import gc
import json
import os
import threading
import time
import traceback
from collections import deque
from dataclasses import MISSING, asdict, dataclass, field, fields
from pathlib import Path

from . import __version__, audio, catalogue, langues as langues_mod
from .catalogue import OPTIONS_PAR_ID, chemin_modele
from .decoupage import decouper
from .identifiants import CATEGORIES, CATEGORIES_OBLIGATOIRES, DEFAUT as CATEGORIES_DEFAUT, DUREE_MIN_S, SEUIL_PAROLE, VERSION_DECISION, \
    Detecteur, classe_ecart, decider
from .inventaire import inventorier
from .textes import Texte, de_exception, joint, structure
from .sortie import (CLASSES_REPECHABLES, deplacer_troncon, dossier_troncon, ecrire_json, ecrire_readme, journaliser_validation,
                     lire_manifeste, localiser_troncon, maintenant, nom_troncon, repeche_acquis)
from .termes import Termes
from .vad import SileroVAD, probas_energie, probs_to_segments

ETAPES = [("inventaire", "Inventaire des fichiers", 0.03), ("lid", "Identification de la langue", 0.10),
          ("decoupage", "Découpage en tronçons", 0.12), ("asr", "Transcription", 0.55),
          ("identifiants", "Détection des identifiants", 0.10), ("export", "Écriture des tronçons", 0.10)]

CLES_DECISION = ("identifiants", "categories", "seuil_confiance", "seuil_parole", "duree_min_s")
MODELE_PAROLE = "silero-vad-v6"                # mesure de parole des tronçons (indépendante du VAD de découpage)
# Hors de toute empreinte : la cible est le répertoire lui-même (le renommer ne doit pas empêcher la reprise), et le
# nombre de fils ne change pas le résultat.
# `fichier_termes` (P1.38) y figure aussi : sa place est dans l'empreinte de DÉCISION, sous la forme de l'empreinte SHA-256 du
# contenu (le chemin ne dit pas si la liste a changé), et seulement quand une liste est donnée, pour ne pas rejouer le tri
# des cibles d'avant.
CLES_HORS_EMPREINTE = ("cible", "threads", "fichier_termes")
POINT_DE_REPRISE_ASR = 5                       # tronçons transcrits entre deux écritures du fichier partiel


@dataclass
class Config:
    source: str
    cible: str
    mode: str = "portable"
    lid: str = "lid-whisper-turbo"
    decoupage: str = "vad"                       # vad | diarisation | les_deux
    vad: str = "vad-silero-rappel"
    diarisation: str = "diar-pyannote-wespeaker"
    asr: str = "asr-whisper-turbo"
    identifiants: str = "id-gliner"
    langues: list[str] = field(default_factory=lambda: list(langues_mod.DEFAUT))
    categories: list[str] = field(default_factory=lambda: list(CATEGORIES_DEFAUT))
    lid_par_troncon: bool = False
    format: str = "source"                       # source | wav | mp3
    seuil_confiance: float = 0.55
    seuil_parole: float = SEUIL_PAROLE           # sous ce maximum de parole Silero, le tronçon est écarté ; 0 = filtre coupé
    duree_min_s: float = DUREE_MIN_S             # sous cette durée (s), le tronçon n'est pas retenu pour l'écoute ; 0 = filtre coupé
    min_s: float = 1.5
    max_s: float = 15.0
    beam_size: int = 5                           # faisceau de décodage Whisper : 5 = qualité, 1 = rapide
    threads: int = 0
    fichier_termes: str = ""                     # liste de termes à bannir propre au site (P1.38) ; "" = aucune

    def __post_init__(self):
        # chemins absolus dès la construction : l'empreinte ne doit pas dépendre du répertoire courant du lancement
        self.source = str(Path(self.source).expanduser().resolve())
        self.cible = str(Path(self.cible).expanduser().resolve())
        if self.fichier_termes:
            self.fichier_termes = str(Path(self.fichier_termes).expanduser().resolve())
        # âge et date ne se décochent pas (P1.33) : ajoutés d'office, avant toute empreinte de décision
        if isinstance(self.categories, list) and any(c not in self.categories for c in CATEGORIES_OBLIGATOIRES):
            inconnues = [c for c in self.categories if c not in CATEGORIES]
            if not inconnues:
                self.categories = [c for c in CATEGORIES if c in self.categories or c in CATEGORIES_OBLIGATOIRES]

    def verifier(self) -> None:
        if self.mode not in catalogue.MODES:
            raise ValueError(Texte("srv.cfg.mode", "mode inconnu : {mode}", mode=self.mode))
        if self.decoupage not in ("vad", "diarisation", "les_deux"):
            raise ValueError(Texte("srv.cfg.decoupage", "découpage inconnu : {decoupage}", decoupage=self.decoupage))
        etapes = {"lid": self.lid, "asr": self.asr, "identifiants": self.identifiants}
        if self.decoupage in ("vad", "les_deux"):
            etapes["vad"] = self.vad
        if self.decoupage in ("diarisation", "les_deux"):
            etapes["diarisation"] = self.diarisation
        for etape, oid in etapes.items():
            o = OPTIONS_PAR_ID.get(oid)
            if o is None or o.etape != etape or self.mode not in o.modes:
                raise ValueError(Texte("srv.cfg.option_invalide", "option {option} invalide pour l'étape {etape} en mode {mode}",
                                       option=repr(oid), etape=etape, mode=self.mode))
            ok, motif = catalogue.option_disponible(o)
            if not ok:
                raise ValueError(Texte("srv.cfg.option_indisponible", "option {option} indisponible : {motif}", option=oid, motif=motif))
        if not isinstance(self.langues, list):
            raise ValueError(Texte("srv.cfg.langues_liste", "langues : liste de codes attendue"))
        langues_mod.valider(self.langues)
        if not isinstance(self.categories, list):
            raise ValueError(Texte("srv.cfg.categories_liste", "categories : liste attendue"))
        inconnues = [c for c in self.categories if c not in CATEGORIES]
        if inconnues:
            raise ValueError(Texte("srv.cfg.categories_inconnues", "catégories d'identifiants inconnues : {inconnues}", inconnues=str(inconnues)))
        self.categories = list(dict.fromkeys(self.categories))
        if not isinstance(self.fichier_termes, str):
            raise ValueError(Texte("srv.cfg.fichier_termes", "fichier_termes : chemin attendu"))
        if self.fichier_termes:
            self.termes()                      # fichier absent, illisible ou terme invalide : refus avant tout calcul
        if self.format not in ("source", "wav", "mp3"):
            raise ValueError(Texte("srv.cfg.format", "format inconnu : {format}", format=self.format))
        for nom, v, lo, hi in (("seuil_confiance", self.seuil_confiance, 0.0, 1.0),
                               ("seuil_parole", self.seuil_parole, 0.0, 1.0), ("duree_min_s", self.duree_min_s, 0.0, 30.0), ("min_s", self.min_s, 0.2, 60.0),
                               ("max_s", self.max_s, 1.0, 120.0)):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not lo <= v <= hi:
                raise ValueError(Texte("srv.cfg.nombre", "{nom} : nombre attendu entre {lo} et {hi}, reçu {valeur}",
                                       nom=nom, lo=lo, hi=hi, valeur=repr(v)))
        if not 2 * self.min_s <= self.max_s:
            raise ValueError(Texte("srv.cfg.min_max", "il faut 2 × min_s <= max_s"))
        if isinstance(self.beam_size, bool) or not isinstance(self.beam_size, int) or not 1 <= self.beam_size <= 10:
            raise ValueError(Texte("srv.cfg.faisceau", "beam_size : entier attendu entre 1 et 10, reçu {valeur}", valeur=repr(self.beam_size)))
        if self.mode == "gpu":
            ok, motif = catalogue.gpu_disponible()
            if not ok:
                raise ValueError(Texte("srv.cfg.gpu", "mode GPU indisponible : {motif}", motif=motif))
        src, cib = Path(self.source), Path(self.cible)
        if not src.is_dir():
            raise ValueError(Texte("srv.source_introuvable", "répertoire source introuvable : {chemin}", chemin=src))
        if cib == src or src in cib.parents:
            raise ValueError(Texte("srv.cfg.cible_dans_source", "la cible ne peut pas être la source ni un de ses sous-répertoires"))

    def empreinte(self) -> dict:
        """Tout ce qui décrit le traitement (pour le manifeste et le README) ; fils de calcul exclus."""
        d = asdict(self)
        d.pop("threads")
        return d

    def empreinte_lourde(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k not in CLES_DECISION and k not in CLES_HORS_EMPREINTE}

    def termes(self) -> Termes | None:
        """Liste de termes du site, relue à chaque appel (le contenu du fichier fait foi, non son chemin)."""
        return Termes.lire(self.fichier_termes) if self.fichier_termes else None

    def empreinte_decision(self) -> dict:
        d = {k: getattr(self, k) for k in CLES_DECISION} | {"version_decision": VERSION_DECISION}
        if self.fichier_termes:
            d["termes"] = self.termes().empreinte
        return d

    @classmethod
    def depuis_manifeste(cls, cible: str | Path) -> "Config":
        """Reconstitue la configuration d'une cible déjà traitée (pour recalculer ses décisions)."""
        noms = {f.name for f in fields(cls)}
        cfg = cls(**{k: v for k, v in lire_manifeste(Path(cible))["config"].items() if k in noms})
        cfg.cible = str(Path(cible).resolve())     # le dossier donné fait foi : une cible copiée ou déplacée ne réécrit pas l'original
        return cfg


def _defaut(nom: str):
    f = Config.__dataclass_fields__[nom]
    return f.default_factory() if f.default_factory is not MISSING else f.default


def _meme_source(ancienne: str, courante: str) -> bool:
    """Les cibles écrites avant la 0.2 enregistraient la source telle que saisie, parfois en chemin relatif au
    répertoire de lancement, irrésoluble ensuite : on la compare alors par son nom seul."""
    a = Path(ancienne)
    if a.is_absolute():
        return str(a.resolve()) == courante
    return a.name == Path(courante).name


class Arret(Exception):
    pass


class Etat:
    """Progression publiée au serveur (lecture concurrente sous verrou)."""

    def __init__(self):
        self._v = threading.Lock()
        self.journal: deque[str] = deque(maxlen=300)
        self.journal_i18n: deque = deque(maxlen=300)    # même ligne : (heure, structure traduisible ou None)
        self.echo = None                     # fonction appelée à chaque ligne de journal (CLI)
        self.reinit()

    def reinit(self, cible: str = ""):
        self.statut, self.cible, self.erreur = "pret", cible, None
        self.erreur_i18n = None
        self.etape, self.libelle, self.fait, self.total, self.fichier = 0, "", 0.0, 0.0, ""
        self.debut = self.fin = None
        self.arreter = False

    def log(self, msg: str, i18n: dict | None = None) -> None:
        heure = time.strftime('%H:%M:%S')
        ligne = f"{heure} {msg}"
        if i18n is None and isinstance(msg, Texte):
            i18n = structure(msg)
        with self._v:
            self.journal.append(ligne)
            self.journal_i18n.append((heure, i18n))
        if self.echo:
            self.echo(ligne)

    def maj(self, **kw) -> None:
        with self._v:
            for k, v in kw.items():
                setattr(self, k, v)

    def instantane(self) -> dict:
        with self._v:
            poids_avant = sum(p for _, _, p in ETAPES[:self.etape])
            frac = (self.fait / self.total) if self.total else 0.0
            glob = poids_avant + (ETAPES[self.etape][2] * frac if self.etape < len(ETAPES) else 0)
            if self.statut == "termine":
                glob = 1.0
            ecoule = (time.time() - self.debut) if self.debut else 0.0
            if self.fin:
                ecoule = self.fin - self.debut
            eta = (ecoule / glob - ecoule) if (self.statut == "en_cours" and glob > 0.02) else None
            return {"statut": self.statut, "cible": self.cible, "erreur": self.erreur,
                    "etape": self.etape + 1, "n_etapes": len(ETAPES), "etape_libelle": self.libelle,
                    "etape_cle": ETAPES[self.etape][0] if self.libelle and self.etape < len(ETAPES) else None,
                    "erreur_i18n": self.erreur_i18n,
                    "fait": round(self.fait, 1), "total": round(self.total, 1), "fichier": self.fichier,
                    "pct_etape": round(100 * frac, 1), "pct_global": round(100 * min(glob, 1.0), 1),
                    "ecoule_s": round(ecoule), "restant_s": round(eta) if eta is not None else None,
                    "journal": list(self.journal)[-40:], "journal_i18n": list(self.journal_i18n)[-40:]}


def _threads(cfg: Config) -> int:
    return cfg.threads or max(1, min(8, (os.cpu_count() or 2)))


def _ort_providers(mode: str) -> list[str]:
    import onnxruntime as ort
    dispo = ort.get_available_providers()
    if mode == "gpu" and "CUDAExecutionProvider" in dispo:
        return ["CUDAExecutionProvider", "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]


class Pipeline:
    def __init__(self, cfg: Config, etat: Etat | None = None, *, redecision: bool = False):
        """`redecision=True` force le recalcul des décisions d'une cible déjà traitée, même à réglages identiques
        (le détecteur a changé sans que sa version ait bougé, ou l'on veut rejouer le tri)."""
        self.cfg = cfg
        self.etat = etat or Etat()
        self.cible = Path(cfg.cible).resolve()
        self.travail = self.cible / ".travail"
        self.redecision = redecision
        self._whisper = None
        self._whisper_id = None
        self._silero_parole = None
        self._parole_signalee = False

    # ---------- outils ----------
    def _verif_arret(self):
        if self.etat.arreter:
            raise Arret()

    def _lire(self, nom: str):
        p = self.travail / nom
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def _ecrire(self, nom: str, obj) -> None:
        p = self.travail / nom
        p.parent.mkdir(parents=True, exist_ok=True)
        ecrire_json(p, obj)

    def _whisper_pour(self, oid: str):
        from .whisper import Whisper
        mid = OPTIONS_PAR_ID[oid].modeles[0]
        if self._whisper_id != mid:
            self._liberer_whisper()
            gpu = self.cfg.mode == "gpu"
            ct = ("float16" if mid.endswith("fp16") else "int8_float16") if gpu else "int8"
            self.etat.log(Texte("srv.log.chargement", "chargement de {modele} ({materiel}, {calcul}, faisceau {faisceau})",
                                modele=mid, materiel="cuda" if gpu else "cpu", calcul=ct, faisceau=self.cfg.beam_size))
            self._whisper = Whisper(chemin_modele(mid), device="cuda" if gpu else "cpu", compute_type=ct,
                                    threads=_threads(self.cfg), beam_size=self.cfg.beam_size)
            self._whisper_id = mid
        return self._whisper

    def _liberer_whisper(self):
        self._whisper = self._whisper_id = None
        gc.collect()

    def _parole_max(self, s: dict, n: int) -> list[float] | None:
        """Probabilité de parole maximale de chaque tronçon d'une source (Silero v6, 16 kHz, sans hystérésis), mise en
        cache dans `.travail/parole/` : une re-décision ne relit pas l'audio. `None` si le filtre est coupé ou si le modèle
        est absent (dit une fois) : le tri se fait alors sans ce motif."""
        if not self.cfg.seuil_parole > 0:
            return None
        nom = f"parole/{s['x']}.json"
        deja = self._lire(nom)
        if deja is not None and len(deja) == n:
            return deja
        if not catalogue.modele_present(MODELE_PAROLE):
            if not self._parole_signalee:
                self.etat.log(Texte("srv.log.parole_absent", "ATTENTION : {modele} absent, les tronçons sans parole ne sont pas filtrés",
                                    modele=MODELE_PAROLE))
                self._parole_signalee = True
            return None
        if self._silero_parole is None:
            self._silero_parole = SileroVAD(chemin_modele(MODELE_PAROLE), rate=16000, threads=_threads(self.cfg))
        x16, _ = audio.charger(s["chemin"])
        troncons = self._lire(f"decoupage/{s['x']}.json")["troncons"]
        vals = [round(float(max(self._silero_parole.probas(x16[int(t["start"] * audio.SR): int(t["end"] * audio.SR)]))), 4)
                for t in troncons]
        self._ecrire(nom, vals)
        return vals

    def _etape(self, i: int, total: float):
        self._verif_arret()
        self.etat.maj(etape=i, libelle=ETAPES[i][1], fait=0.0, total=float(total), fichier="")
        self.etat.log(Texte("srv.log.etape", "étape {i}/{n} : {libelle}", i=i + 1, n=len(ETAPES),
                            libelle=Texte(f"etape.{ETAPES[i][0]}", ETAPES[i][1])))

    # ---------- exécution ----------
    def preparer_cible(self) -> None:
        """Cible neuve : elle doit être vide. Cible déjà traitée : l'empreinte lourde doit être identique (sinon refus),
        et une empreinte de décision différente, ou `redecision`, met de côté les verdicts en cache pour les recalculer.
        Les deux empreintes sont réécrites au format courant (une cible d'avant la 0.2 n'avait qu'un `config.json`)."""
        self.cible.mkdir(parents=True, exist_ok=True)
        self.travail.mkdir(exist_ok=True)
        cfgp, decp = self.travail / "config.json", self.travail / "decision.json"
        lourde, decision = self.cfg.empreinte_lourde(), self.cfg.empreinte_decision()
        if cfgp.exists():
            ancienne = json.loads(cfgp.read_text(encoding="utf-8"))
            ancienne_lourde = {k: ancienne.get(k, _defaut(k)) for k in lourde}
            ecart = [k for k in lourde if k != "source" and ancienne_lourde[k] != lourde[k]]
            if ecart or not _meme_source(ancienne_lourde["source"], lourde["source"]):
                raise ValueError(Texte("srv.cible.autres_reglages",
                                       "cette cible contient déjà un traitement fait avec d'autres réglages de transcription "
                                       "ou une autre source ({ecart}) : choisir une cible vide, ou relancer avec les mêmes "
                                       "réglages pour reprendre", ecart=", ".join(ecart) or "source"))
            if decp.exists():
                ancienne_dec = json.loads(decp.read_text(encoding="utf-8"))
            else:                                  # cible d'avant la 0.2 : décisions rendues par une logique antérieure
                ancienne_dec = {k: ancienne.get(k) for k in CLES_DECISION} | {"version_decision": 1}
            if ancienne_dec != decision or self.redecision:
                self.redecision = True
                change = [k for k in decision if ancienne_dec.get(k) != decision[k]]
                quoi = (Texte("srv.log.autres_reglages", "autres réglages de tri ({change})", change=", ".join(change))
                        if change else Texte("srv.log.tri_rejoue", "tri rejoué"))
                self.etat.log(Texte("srv.log.redecision", "mêmes réglages de transcription, {quoi} : les décisions sont "
                                    "recalculées sans retranscrire, les tronçons déplacés", quoi=quoi))
                anciens = self.travail / "identifiants"
                if anciens.exists():
                    base = self.travail / f"identifiants.{time.strftime('%Y%m%d-%H%M%S')}"
                    cote = next(p for p in [base] + [base.with_name(f"{base.name}-{i}") for i in range(2, 1000)]
                                if not p.exists())
                    anciens.rename(cote)
            else:
                self.etat.log(Texte("srv.log.reprise", "même configuration : reprise du travail déjà fait"))
        else:
            autres = [p for p in self.cible.iterdir() if p.name != ".travail"]
            if autres:
                raise ValueError(Texte("srv.cible.non_vide", "la cible n'est pas vide : choisir un répertoire vide ou nouveau"))
        ecrire_json(cfgp, lourde)
        ecrire_json(decp, decision)

    def executer(self) -> dict:
        self.cfg.verifier()
        self.etat.maj(statut="en_cours", debut=time.time(), cible=str(self.cible))
        try:
            self.preparer_cible()
            sources = self.inventaire()
            self.lid(sources)
            self.decoupage(sources)
            self.asr(sources)
            self._liberer_whisper()
            self.identifiants(sources)
            man = self.export(sources)
            self.etat.maj(statut="termine", fin=time.time(), etape=len(ETAPES) - 1, fait=1.0, total=1.0)
            self.etat.log(Texte("srv.log.termine", "terminé : {n} tronçons, {ok} anonymisés à valider", n=len(man["troncons"]),
                                ok=sum(t["statut"] == "anonymise" for t in man["troncons"])))
            return man
        except Arret:
            self.etat.maj(statut="arrete", fin=time.time())
            self.etat.log(Texte("srv.log.arrete", "arrêté à la demande ; relancer avec les mêmes réglages reprend le travail"))
            raise
        except Exception as e:
            message = e.args[0] if de_exception(e) else None
            self.etat.maj(statut="erreur", fin=time.time(), erreur=f"{e.__class__.__name__} : {e}",
                          erreur_i18n=structure(joint(f"{e.__class__.__name__} : ", message)) if message else None)
            self.etat.log("ERREUR " + "".join(traceback.format_exception_only(e)).strip(),
                          structure(joint(Texte("srv.log.erreur", "ERREUR "), f"{e.__class__.__name__}: ", message))
                          if message else None)
            raise
        finally:
            self._liberer_whisper()

    # 1
    def inventaire(self) -> list[dict]:
        self._etape(0, 1)
        deja = self._lire("sources.json")
        if deja is not None:
            self.etat.maj(fait=1.0)
            return deja
        srcs = inventorier(Path(self.cfg.source),
                           progression=lambda i, n, rel: self.etat.maj(fait=i / max(n, 1), fichier=rel))
        out = []
        for s in srcs:
            d = s.dict()
            try:
                d["duree_s"] = round(audio.duree(s.chemin), 3)
            except Exception as e:
                d["duree_s"], d["erreur"] = 0.0, f"illisible : {e}"
                self.etat.log(Texte("srv.log.illisible", "{fichier} illisible ({erreur})", fichier=s.relatif, erreur=str(e)))
            out.append(d)
        n_doubl = sum(len(d["doublons"]) for d in out)
        parties = [Texte("srv.log.fichiers", "{n} fichiers audio distincts", n=len(out))]
        if n_doubl:
            parties.append(Texte("srv.log.doublons", ", {n} doublon(s) de contenu ignoré(s)", n=n_doubl))
        self.etat.log(joint(*parties))
        if not out:
            raise ValueError(Texte("srv.aucun_audio", "aucun fichier audio dans la source"))
        self._ecrire("sources.json", out)
        return out

    def _valides(self, sources):
        return [s for s in sources if not s.get("erreur")]

    # 2
    def lid(self, sources) -> None:
        srcs = self._valides(sources)
        self._etape(1, sum(s["duree_s"] for s in srcs))
        a_faire = [s for s in srcs if self._lire(f"lid/{s['x']}.json") is None]
        fait = sum(s["duree_s"] for s in srcs if s not in a_faire)
        self.etat.maj(fait=fait)
        if not a_faire:
            return
        w = self._whisper_pour(self.cfg.lid)
        for s in a_faire:
            self._verif_arret()
            self.etat.maj(fichier=s["relatif"])
            x16, _ = audio.charger(s["chemin"])
            r = w.identifier(x16, self.cfg.langues)
            self._ecrire(f"lid/{s['x']}.json", r)
            self.etat.log(f"x={s['x']} {s['relatif']} : {r['langue']} ({r['confiance']:.2f})")
            fait += s["duree_s"]
            self.etat.maj(fait=fait)

    # 3
    def decoupage(self, sources) -> None:
        srcs = self._valides(sources)
        self._etape(2, sum(s["duree_s"] for s in srcs))
        a_faire = [s for s in srcs if self._lire(f"decoupage/{s['x']}.json") is None]
        fait = sum(s["duree_s"] for s in srcs if s not in a_faire)
        self.etat.maj(fait=fait)
        if not a_faire:
            return
        mode = self.cfg.decoupage
        vad_opt = OPTIONS_PAR_ID[self.cfg.vad] if mode in ("vad", "les_deux") else None
        silero = None
        if vad_opt and vad_opt.modeles:
            silero = SileroVAD(chemin_modele(vad_opt.modeles[0]), rate=vad_opt.params.get("rate", 16000),
                               threads=_threads(self.cfg))
        diar = None
        if mode in ("diarisation", "les_deux"):
            from .diarisation import Diariseur
            o = OPTIONS_PAR_ID[self.cfg.diarisation]
            diar = Diariseur(chemin_modele(o.modeles[0]), chemin_modele(o.modeles[1]), seuil=o.params.get("seuil", 0.5),
                             threads=_threads(self.cfg))
        for s in a_faire:
            self._verif_arret()
            self.etat.maj(fichier=s["relatif"])
            x16, _ = audio.charger(s["chemin"])
            dur = len(x16) / audio.SR
            parole, tours = None, None
            if silero is not None:
                probas, frame_s = silero.probas(x16), silero.frame_s
            else:
                probas, frame_s = probas_energie(x16), 0.032
            if vad_opt is not None:
                p = {k: v for k, v in vad_opt.params.items() if k != "rate"}
                if not vad_opt.modeles:                                      # énergie
                    p = {"threshold": 0.5, "min_silence_s": 0.4, "pad_s": 0.1, "min_speech_s": 0.25}
                parole = probs_to_segments(probas, frame_s, duration_s=dur, **p)
            if diar is not None:
                tours = diar.tours(x16)
            troncons, ecartes = decouper(mode, parole, tours, probas, frame_s, min_s=self.cfg.min_s, max_s=self.cfg.max_s)
            self._ecrire(f"decoupage/{s['x']}.json", {
                "troncons": [asdict(t) for t in troncons], "ecartes_courts": ecartes,
                "parole_s": round(sum(p.end - p.start for p in parole), 2) if parole is not None else None,
                "n_locuteurs": len({t.locuteur for t in tours}) if tours is not None else None})
            parties = [Texte("srv.log.troncons", "x={x} : {n} tronçons", x=s["x"], n=len(troncons))]
            if tours is not None:
                parties.append(Texte("srv.log.locuteurs", ", {n} locuteur(s)", n=len({t.locuteur for t in tours})))
            self.etat.log(joint(*parties))
            fait += s["duree_s"]
            self.etat.maj(fait=fait)
        silero = diar = None
        gc.collect()

    # 4
    def asr(self, sources) -> None:
        srcs = self._valides(sources)
        decs = {s["x"]: self._lire(f"decoupage/{s['x']}.json") for s in srcs}
        duree_tr = lambda x: sum(t["end"] - t["start"] for t in decs[x]["troncons"])  # noqa: E731
        self._etape(3, sum(duree_tr(s["x"]) for s in srcs))
        a_faire = [s for s in srcs if self._lire(f"asr/{s['x']}.json") is None]
        fait = sum(duree_tr(s["x"]) for s in srcs if s not in a_faire)
        self.etat.maj(fait=fait)
        if not a_faire:
            return
        w = self._whisper_pour(self.cfg.asr)
        for s in a_faire:
            self._verif_arret()
            self.etat.maj(fichier=s["relatif"])
            lid = self._lire(f"lid/{s['x']}.json")
            troncons = decs[s["x"]]["troncons"]
            # point de reprise : un fichier partiel par source, réécrit tous les POINT_DE_REPRISE_ASR tronçons et à
            # l'arrêt, puis promu en résultat final par renommage (un appel de 5 min coûte plus de 10 min de CPU)
            partiel = f"asr/{s['x']}.partiel.json"
            res = self._lire(partiel) or []
            if len(res) > len(troncons):
                res = []
            if res:
                self.etat.log(Texte("srv.log.reprise_troncon", "x={x} : reprise au tronçon {i}/{n}", x=s["x"], i=len(res) + 1,
                                    n=len(troncons)))
                fait += sum(t["end"] - t["start"] for t in troncons[:len(res)])
                self.etat.maj(fait=fait)
            x16, _ = audio.charger(s["chemin"])
            try:
                for t in troncons[len(res):]:
                    self._verif_arret()
                    seg = x16[int(t["start"] * audio.SR): int(t["end"] * audio.SR)]
                    langue = lid["langue"]
                    info_l = None
                    if self.cfg.lid_par_troncon and len(seg) >= 2 * audio.SR:
                        info_l = w.identifier(seg, self.cfg.langues, n_fenetres=1)
                        if info_l["langue"] != langues_mod.AUTRE:
                            langue = info_l["langue"]
                    r = w.transcrire(seg, langue)
                    r.update({"langue": langue, "lid_troncon": info_l, "mixte": langue != lid["langue"]})
                    res.append(r)
                    fait += t["end"] - t["start"]
                    self.etat.maj(fait=fait)
                    if len(res) % POINT_DE_REPRISE_ASR == 0:
                        self._ecrire(partiel, res)
            except Arret:
                self._ecrire(partiel, res)
                raise
            self._ecrire(partiel, res)
            os.replace(self.travail / partiel, self.travail / f"asr/{s['x']}.json")
            self.etat.log(Texte("srv.log.transcrits", "x={x} : {n} tronçons transcrits", x=s["x"], n=len(res)))

    # 5
    def identifiants(self, sources) -> None:
        srcs = self._valides(sources)
        self._etape(4, len(srcs))
        a_faire = [s for s in srcs if self._lire(f"identifiants/{s['x']}.json") is None]
        self.etat.maj(fait=len(srcs) - len(a_faire))
        if not a_faire:
            return
        o = OPTIONS_PAR_ID[self.cfg.identifiants]
        dets = o.params["detecteurs"]
        dossiers = {}
        for mid in o.modeles:
            dossiers["gliner" if mid.startswith("gliner") else "xlmr"] = chemin_modele(mid)
        det = Detecteur(dets, self.cfg.categories, dossiers, threads=_threads(self.cfg),
                        providers=_ort_providers(self.cfg.mode), termes=self.cfg.termes())
        for s in a_faire:
            self._verif_arret()
            self.etat.maj(fichier=s["relatif"])
            asr = self._lire(f"asr/{s['x']}.json")
            parole = self._parole_max(s, len(asr)) or [None] * len(asr)
            trs = self._lire(f"decoupage/{s['x']}.json")["troncons"]
            verdicts = [decider(r, det.detecter(r["texte"]), seuil_confiance=self.cfg.seuil_confiance, parole_max=pm,
                                seuil_parole=self.cfg.seuil_parole, duree_s=t["end"] - t["start"],
                                duree_min_s=self.cfg.duree_min_s).dict() for r, pm, t in zip(asr, parole, trs)]
            self._ecrire(f"identifiants/{s['x']}.json", verdicts)
            n_ok = sum(v["statut"] == "anonymise" for v in verdicts)
            self.etat.log(Texte("srv.log.sans_identifiant", "x={x} : {ok}/{n} tronçons sans identifiant détecté", x=s["x"], ok=n_ok,
                                n=len(verdicts)))
            self.etat.maj(fait=self.etat.fait + 1)
        self._silero_parole = None
        gc.collect()

    # 6
    def export(self, sources) -> dict:
        """Écrit chaque tronçon là où son statut et sa validation le placent. Un tronçon déjà extrait mais rangé ailleurs
        (re-décision) est DÉPLACÉ ; une validation humaine « valide » dont le tronçon est désormais jugé non anonymisé est
        révoquée : il quitte `final/`, et `validation.jsonl` en garde la trace."""
        srcs = self._valides(sources)
        self._etape(5, len(srcs))
        manp = self.cible / "manifeste.json"
        anciennes = {}
        if manp.exists():
            anciennes = {t["nom"]: t for t in json.loads(manp.read_text(encoding="utf-8"))["troncons"]}
        man = {"version": 1, "outil": __version__, "cree": maintenant(), "config": self.cfg.empreinte(),
               "sources": [], "troncons": []}
        deplaces, revoques = 0, []
        for s in sources:
            self._verif_arret()
            self.etat.maj(fichier=s["relatif"])
            entree = dict(s)
            if s.get("erreur"):
                man["sources"].append(entree)
                continue
            lid = self._lire(f"lid/{s['x']}.json")
            dec = self._lire(f"decoupage/{s['x']}.json")
            asr = self._lire(f"asr/{s['x']}.json")
            ver = self._lire(f"identifiants/{s['x']}.json")
            parole = self._lire(f"parole/{s['x']}.json") or [None] * len(asr)
            entree.update({"langue": lid["langue"], "langue_info": lid, "ecartes_courts": dec["ecartes_courts"],
                           "n_locuteurs": dec.get("n_locuteurs"), "parole_s": dec.get("parole_s")})
            man["sources"].append(entree)
            ext = s["ext"] if self.cfg.format == "source" else self.cfg.format
            ext = ext if ext in ("wav", "mp3") else "wav"
            xn = sr = None
            for y, (t, r, v, pm) in enumerate(zip(dec["troncons"], asr, ver, parole), start=1):
                nom = nom_troncon(s["x"], y)
                ent = {"nom": nom, "x": s["x"], "y": y, "ext": ext, "debut": t["start"], "fin": t["end"],
                       "locuteur": t.get("locuteur"), "langue": r["langue"], "langue_appel": lid["langue"],
                       "mixte": r.get("mixte", False), "statut": v["statut"], "motifs": v["motifs"],
                       "entites": v["entites"], "texte": r["texte"], "confiance": r["confiance"],
                       "hallucination": r.get("hallucination"), "parole_max": pm, "validation": None, "valide_le": None}
                ent["classe_ecart"] = classe_ecart(v["motifs"], v["entites"])
                ancien = anciennes.get(nom)
                if ancien and ancien.get("repechage") and ent["classe_ecart"] in CLASSES_REPECHABLES:
                    ent["repechage"] = ancien["repechage"]             # votes de la double écoute : propriété de l'audio
                if ancien and ancien.get("validation"):
                    if v["statut"] == "anonymise":
                        ent["validation"], ent["valide_le"] = ancien["validation"], ancien.get("valide_le")
                    elif ancien.get("repeche") and ent["classe_ecart"] in CLASSES_REPECHABLES and repeche_acquis(ent.get("repechage")):
                        ent["repeche"], ent["validation"], ent["valide_le"] = True, "valide", ancien.get("valide_le")
                    else:                          # l'outil juge désormais le tronçon non anonymisé : la validation tombe
                        revoques.append(nom)
                        journaliser_validation(self.cible, nom, "revoque", "outil",
                                               ancienne=ancien["validation"], motifs=v["motifs"])
                d = dossier_troncon(self.cible, ent)
                f_audio = d / f"{nom}.{ext}"
                if not f_audio.exists():
                    ailleurs = localiser_troncon(self.cible, ent)
                    if ailleurs is not None:
                        deplacer_troncon(ailleurs, d, ent)
                        deplaces += 1
                    else:
                        if xn is None:
                            xn, sr = audio.charger(s["chemin"], None)
                        d.mkdir(parents=True, exist_ok=True)
                        audio.ecrire(f_audio, xn[int(t["start"] * sr): int(t["end"] * sr)], sr)
                        (d / f"{nom}.txt").write_text(r["texte"] + "\n", encoding="utf-8")
                man["troncons"].append(ent)
            self.etat.maj(fait=self.etat.fait + 1)
        ecrire_json(manp, man)
        ecrire_readme(self.cible, man)
        if deplaces or revoques:
            parties = [Texte("srv.log.deplaces", "re-décision : {n} tronçon(s) déplacé(s)", n=deplaces)]
            if revoques:
                parties.append(Texte("srv.log.revoques", ", {n} validation(s) révoquée(s) : {noms}", n=len(revoques),
                                     noms=", ".join(revoques[:10]) + (" …" if len(revoques) > 10 else "")))
            self.etat.log(joint(*parties))
        return man
