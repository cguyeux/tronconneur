"""Catalogue des modèles et des options proposées par étape, source unique pour l'interface, la CLI et la préparation.

Deux notions distinctes :
- un MODÈLE est un jeu de fichiers sous `modeles/<id>/`, avec sa source, sa licence et sa taille ;
- une OPTION est un choix de menu pour une étape et un mode (portable ou gpu), qui s'appuie sur zéro, un ou plusieurs
  modèles. Les options d'une étape sont rangées par qualité ATTENDUE décroissante : c'est un ordre tiré de la
  littérature et du banc IAppels, pas une mesure sur des appels d'urgence réels, et l'interface le dit.

Seuls des modèles à licence redistribuable figurent ici, puisqu'ils sont embarqués dans l'archive.
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .textes import Texte

ETAPES = ("lid", "vad", "diarisation", "asr", "identifiants")
MODES = ("portable", "gpu")


@dataclass(frozen=True)
class Modele:
    id: str
    libelle: str
    licence: str
    source: dict                      # {"type": "hf", "repo", "revision", "fichiers"} | {"type": "url", ...} | {"type": "ct2", ...}
    taille_mo: int
    pack: str = "portable"            # "portable" : archive de base ; "gpu" : pack GPU
    attribution: str = ""


@dataclass(frozen=True)
class Option:
    id: str
    etape: str
    modes: tuple[str, ...]
    libelle: str
    modeles: tuple[str, ...] = ()
    params: dict = field(default_factory=dict)
    note: str = ""


WHISPER_FICHIERS = ["config.json", "model.bin", "tokenizer.json", "vocabulary.json", "preprocessor_config.json"]

MODELES: dict[str, Modele] = {m.id: m for m in [
    # Whisper converti en CTranslate2 int8 sur la machine de build (scripts/preparer_modeles.py)
    Modele("whisper-large-v3-turbo-int8", "Whisper large-v3-turbo (CTranslate2 int8)", "MIT",
           {"type": "ct2", "repo": "openai/whisper-large-v3-turbo", "revision": "41f01f3fe87f28c78e2fbf8b568835947dd65ed9", "quantization": "int8"}, 820),
    Modele("whisper-medium-int8", "Whisper medium (CTranslate2 int8)", "MIT",
           {"type": "ct2", "repo": "openai/whisper-medium", "revision": "abdf7c39ab9d0397620ccaea8974cc764cd0953e", "quantization": "int8"}, 780),
    Modele("whisper-small-int8", "Whisper small (CTranslate2 int8)", "MIT",
           {"type": "ct2", "repo": "openai/whisper-small", "revision": "973afd24965f72e36ca33b3055d56a652f456b4d", "quantization": "int8"}, 250),
    Modele("whisper-large-v3-fp16", "Whisper large-v3 (CTranslate2 fp16)", "MIT",
           {"type": "hf", "repo": "Systran/faster-whisper-large-v3", "revision": "edaa852ec7e145841d8ffdb056a99866b5f0a478",
            "fichiers": ["config.json", "model.bin", "tokenizer.json", "vocabulary.json", "preprocessor_config.json"]},
           3090, pack="gpu"),
    Modele("whisper-large-v3-turbo-fp16", "Whisper large-v3-turbo (CTranslate2 fp16)", "MIT",
           {"type": "hf", "repo": "deepdml/faster-whisper-large-v3-turbo-ct2", "revision": "4df90f75321148c3a29a9e2351b7ddf8f5b115a8",
            "fichiers": ["config.json", "model.bin", "tokenizer.json", "vocabulary.json", "preprocessor_config.json"]},
           1620, pack="gpu"),
    Modele("silero-vad-v6", "Silero VAD v6 (ONNX)", "MIT",
           {"type": "hf", "repo": "istupakov/silero-vad-onnx", "revision": "b3e3ee3cce4c11ceb63b1a0b229d916069c1ddf6",
            "fichiers": ["silero_vad.onnx"]}, 2),
    Modele("pyannote-segmentation-3", "pyannote segmentation 3.0 (ONNX, export sherpa-onnx)", "MIT",
           {"type": "url", "archive": "tar.bz2",
            "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-segmentation-models/"
                   "sherpa-onnx-pyannote-segmentation-3-0.tar.bz2",
            "garder": ["model.onnx", "LICENSE", "README.md"]}, 7,
           attribution="pyannote.audio, Hervé Bredin ; export ONNX k2-fsa/sherpa-onnx"),
    Modele("wespeaker-resnet34", "WeSpeaker ResNet34 VoxCeleb (ONNX)", "CC-BY-4.0",
           {"type": "url", "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
                                  "wespeaker_en_voxceleb_resnet34.onnx", "nom": "model.onnx"}, 27,
           attribution="WeSpeaker (wenet-e2e), entraîné sur VoxCeleb ; export ONNX k2-fsa/sherpa-onnx"),
    Modele("campplus-zh-en", "3D-Speaker CAM++ zh-en (ONNX)", "Apache-2.0",
           {"type": "url", "url": "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
                                  "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx", "nom": "model.onnx"}, 28,
           attribution="3D-Speaker (modelscope) ; export ONNX k2-fsa/sherpa-onnx"),
    # Les exports int8 (onnx-community et quantifications dynamiques maison) détruisent GLiNER : rappel de 1 % contre
    # le modèle d'origine sur 800 phrases SIMSAMU. Le fp16 garde 99,6 % des empans et 100 % des phrases à identifiant
    # (scripts/equivalence_gliner.py, 2026-10-14). Même constat pour le XLM-R quantifié de bardsai (rappel 43 %).
    Modele("gliner-multi-pii-fp16", "GLiNER multi PII v1 (ONNX fp16)", "Apache-2.0",
           {"type": "hf", "repo": "onnx-community/gliner_multi_pii-v1", "revision": "2e0397a7e8a250d76c37122232b3cbde42c8d629",
            "fichiers": ["onnx/model_fp16.onnx", "tokenizer.json", "gliner_config.json", "special_tokens_map.json",
                         "added_tokens.json", "tokenizer_config.json"]}, 600,
           attribution="urchade/gliner_multi_pii-v1 (Urchade Zaratiana) ; export ONNX onnx-community"),
    Modele("xlmr-eu-pii-fp16", "XLM-R EU PII multilingue (bardsai, ONNX converti en fp16)", "Apache-2.0",
           {"type": "hf", "repo": "bardsai/eu-pii-anonimization-multilang", "revision": "ce742cd63f3166ea02937de773e1803b0ee43991",
            "fichiers": ["onnx/model.onnx", "tokenizer.json", "tokenizer_config.json", "config.json"], "convertir": "fp16"},
           570, attribution="bardsai/eu-pii-anonimization-multilang ; conversion fp16 IAppels"),
]}

_REGLES = "règles déterministes (téléphones, chiffres dictés, adresses, plaques, courriels, âges, dates)"

OPTIONS: list[Option] = [
    # Identification de langue : Whisper lui-même, sur les classes retenues ; aucun modèle de plus que l'ASR
    Option("lid-whisper-turbo", "lid", ("portable",), "Whisper large-v3-turbo int8", ("whisper-large-v3-turbo-int8",)),
    Option("lid-whisper-medium", "lid", ("portable",), "Whisper medium int8", ("whisper-medium-int8",)),
    Option("lid-whisper-small", "lid", ("portable",), "Whisper small int8 (rapide)", ("whisper-small-int8",)),
    Option("lid-whisper-large-v3", "lid", ("gpu",), "Whisper large-v3 fp16", ("whisper-large-v3-fp16",)),
    Option("lid-whisper-turbo-gpu", "lid", ("gpu",), "Whisper large-v3-turbo fp16", ("whisper-large-v3-turbo-fp16",)),
    # VAD
    Option("vad-silero-rappel", "vad", MODES, "Silero v6, réglage haut rappel (téléphonie)", ("silero-vad-v6",),
           {"rate": 8000, "threshold": 0.15, "min_silence_s": 0.6, "pad_s": 0.2, "min_speech_s": 0.25},
           "réglage mesuré par le banc IAppels (P13.23) : perd le moins de parole sur canal téléphonique"),
    Option("vad-silero-defaut", "vad", MODES, "Silero v6, réglages publiés", ("silero-vad-v6",),
           {"rate": 16000, "threshold": 0.5, "min_silence_s": 0.1, "pad_s": 0.03, "min_speech_s": 0.25}),
    Option("vad-energie", "vad", MODES, "Énergie (sans modèle, dernier recours)", (), {}),
    # Diarisation
    Option("diar-pyannote-wespeaker", "diarisation", MODES, "pyannote 3.0 + WeSpeaker ResNet34",
           ("pyannote-segmentation-3", "wespeaker-resnet34"), {"seuil": 0.5}),
    Option("diar-pyannote-campplus", "diarisation", MODES, "pyannote 3.0 + 3D-Speaker CAM++",
           ("pyannote-segmentation-3", "campplus-zh-en"), {"seuil": 0.5}),
    # ASR
    Option("asr-whisper-turbo", "asr", ("portable",), "Whisper large-v3-turbo int8", ("whisper-large-v3-turbo-int8",)),
    Option("asr-whisper-medium", "asr", ("portable",), "Whisper medium int8", ("whisper-medium-int8",)),
    Option("asr-whisper-small", "asr", ("portable",), "Whisper small int8 (rapide)", ("whisper-small-int8",)),
    Option("asr-whisper-large-v3", "asr", ("gpu",), "Whisper large-v3 fp16", ("whisper-large-v3-fp16",)),
    Option("asr-whisper-turbo-gpu", "asr", ("gpu",), "Whisper large-v3-turbo fp16", ("whisper-large-v3-turbo-fp16",)),
    Option("asr-whisper-medium-gpu", "asr", ("gpu",), "Whisper medium int8", ("whisper-medium-int8",)),
    # Identifiants
    Option("id-union", "identifiants", MODES, "GLiNER PII ∪ XLM-R EU PII + règles",
           ("gliner-multi-pii-fp16", "xlmr-eu-pii-fp16"), {"detecteurs": ["gliner", "xlmr", "regles"]},
           "union de deux détecteurs : plus de rappel, donc plus de tronçons écartés"),
    Option("id-gliner", "identifiants", MODES, "GLiNER PII + règles", ("gliner-multi-pii-fp16",),
           {"detecteurs": ["gliner", "regles"]}, "meilleur détecteur mesuré sur de l'oral transcrit (banc IAppels, P9.4)"),
    Option("id-xlmr", "identifiants", MODES, "XLM-R EU PII + règles", ("xlmr-eu-pii-fp16",),
           {"detecteurs": ["xlmr", "regles"]}),
    Option("id-regles", "identifiants", ("portable", "gpu"), "Règles seules (sans modèle, faible rappel)", (),
           {"detecteurs": ["regles"]}, _REGLES),
]
OPTIONS_PAR_ID = {o.id: o for o in OPTIONS}


@dataclass(frozen=True)
class Profil:
    """Un profil range les choix par étape selon la puissance de la machine. Il ne vit pas dans `Config` (donc dans aucune
    empreinte) : il ne fait que remplir les réglages ; seule la configuration obtenue fait foi pour la reprise."""
    id: str
    libelle: str
    mode: str
    materiel: str                       # machine visée, en clair
    options: dict                       # étape -> identifiant d'option (lid, vad, asr, identifiants)
    beam_size: int
    note: str = ""

    def reglages(self) -> dict:
        return {"mode": self.mode, **self.options, "beam_size": self.beam_size}


# Le tri des identifiants est le MÊME partout (GLiNER + règles, calibré par la décision 4) : le niveau de désensibilisation
# d'un corpus ne doit pas dépendre de la machine qui l'a produit. Seules varient les étapes qui coûtent du calcul, langue
# et transcription (65 % du temps). Les écarts de qualité entre profils sont ATTENDUS, pas mesurés sur des appels réels.
# L'union GLiNER ∪ XLM-R n'est donc pas réservée à gpu_haut : mesurée sur la 911 (P1.15), elle n'ajoute aucune fuite connue
# (0 nette sur 1, 1 plausible sur 3, par un faux positif) et écarte 7 tronçons propres sur 208, des noms de voiture ou d'indicatif.
PROFILS: list[Profil] = [
    Profil("base", "Ordinateur de base", "portable", "portable ordinaire : moins de 8 cœurs ou moins de 16 Go de mémoire",
           {"lid": "lid-whisper-small", "vad": "vad-silero-rappel", "asr": "asr-whisper-small",
            "identifiants": "id-gliner"}, 1,
           "Whisper small int8 et décodage à une hypothèse : le plus rapide, donc le moins exact ; plus de tronçons "
           "écartés faute de confiance."),
    Profil("cpu", "Ordinateur musclé (processeur)", "portable", "station ou serveur : au moins 8 cœurs et 16 Go de mémoire, sans GPU",
           {"lid": "lid-whisper-turbo", "vad": "vad-silero-rappel", "asr": "asr-whisper-turbo",
            "identifiants": "id-gliner"}, 5,
           "Whisper large-v3-turbo int8, faisceau de 5 : réglage de référence de l'outil."),
    Profil("gpu", "Carte graphique classique", "gpu", "GPU NVIDIA de moins de 24 Go (portable ou poste de travail)",
           {"lid": "lid-whisper-turbo-gpu", "vad": "vad-silero-rappel", "asr": "asr-whisper-turbo-gpu",
            "identifiants": "id-gliner"}, 5,
           "Whisper large-v3-turbo fp16 : tient sous 4 Go de mémoire graphique."),
    Profil("gpu_haut", "Carte graphique haut de gamme", "gpu", "GPU NVIDIA d'au moins 24 Go (A100, H100, RTX 3090/4090)",
           {"lid": "lid-whisper-large-v3", "vad": "vad-silero-rappel", "asr": "asr-whisper-large-v3",
            "identifiants": "id-gliner"}, 5,
           "Whisper large-v3 fp16 : le meilleur modèle du catalogue, que seule une carte rapide rend praticable."),
]
PROFILS_PAR_ID = {p.id: p for p in PROFILS}


def options(etape: str, mode: str) -> list[Option]:
    """Options d'une étape pour un mode, dans l'ordre de qualité attendue."""
    return [o for o in OPTIONS if o.etape == etape and mode in o.modes]


def racine_app() -> Path:
    """Racine de l'installation : le répertoire qui contient `modeles/` (archive) ou `outil/` (développement)."""
    env = os.environ.get("TRONCONNEUR_RACINE")
    if env:
        return Path(env)
    ici = Path(__file__).resolve()
    for parent in ici.parents:
        if (parent / "modeles").is_dir():
            return parent
    return ici.parents[2]                                      # outil/ en développement (src/tronconneur/..)


def racine_modeles() -> Path:
    env = os.environ.get("TRONCONNEUR_MODELES")
    return Path(env) if env else racine_app() / "modeles"


def chemin_modele(mid: str) -> Path:
    return racine_modeles() / mid


def modele_present(mid: str) -> bool:
    """Présent si `.complet` existe ET que chaque fichier qu'il liste est là, la somme des tailles étant juste (une
    copie ou une décompression interrompue laisse `.complet` sans les poids). Les sha256 se vérifient à l'assemblage."""
    import json
    d = chemin_modele(mid)
    try:
        info = json.loads((d / ".complet").read_text(encoding="utf-8"))
        return sum((d / f).stat().st_size for f in info["sha256"]) == info["taille_octets"]
    except (OSError, ValueError, KeyError):
        return False


def option_disponible(o: Option) -> tuple[bool, str]:
    manquants = [m for m in o.modeles if not modele_present(m)]
    if manquants:
        return False, Texte("srv.modele_absent", "modèle absent : {modeles}", modeles=", ".join(manquants))
    return True, ""


def gpu_disponible() -> tuple[bool, str]:
    """Le mode GPU exige une carte CUDA visible de CTranslate2. macOS n'a pas de CUDA."""
    if sys.platform == "darwin":
        return False, Texte("srv.gpu.macos", "pas de CUDA sous macOS : le mode portable utilise le processeur")
    try:
        from .cuda import precharger
        precharger()
        import ctranslate2
        n = ctranslate2.get_cuda_device_count()
    except Exception as e:                                    # pragma: no cover - dépend de la machine
        return False, Texte("srv.gpu.ctranslate", "CTranslate2 sans CUDA ({erreur})", erreur=e.__class__.__name__)
    if n < 1:
        return False, Texte("srv.gpu.aucune", "aucune carte NVIDIA CUDA détectée")
    from .cuda import bibliotheques_presentes
    ok, motif = bibliotheques_presentes()
    if not ok:
        return False, Texte("srv.gpu.mais", "{n} carte(s) CUDA, mais {motif}", n=n, motif=motif)
    return True, Texte("srv.gpu.ok", "{n} carte(s) CUDA, {motif}", n=n, motif=motif)


def materiel() -> dict:
    """Ressources visibles par le processus : cœurs (affinité, donc quota d'un conteneur), mémoire vive et mémoire
    graphique en Go. Une valeur inconnue vaut None."""
    try:
        coeurs = len(os.sched_getaffinity(0))
    except AttributeError:                                    # pragma: no cover - macOS, Windows
        coeurs = os.cpu_count()
    try:
        ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (ValueError, OSError, AttributeError):             # pragma: no cover - dépend de la plateforme
        ram = None
    vram = None
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10)
        mesures = [float(v) / 1024 for v in r.stdout.split()] if r.returncode == 0 else []
        vram = max(mesures) if mesures else None
    except (OSError, ValueError, subprocess.SubprocessError):  # pragma: no cover - pas de pilote NVIDIA
        pass
    return {"coeurs": coeurs, "ram_go": ram, "vram_go": vram}


def profil_disponible(p: Profil) -> tuple[bool, str]:
    """Un profil est utilisable si son mode l'est et si chaque modèle de ses options est installé."""
    if p.mode == "gpu":
        ok, motif = gpu_disponible()
        if not ok:
            return False, motif
    for oid in p.options.values():
        ok, motif = option_disponible(OPTIONS_PAR_ID[oid])
        if not ok:
            return False, motif
    return True, ""


def profil_conseille(m: dict | None = None) -> str:
    """Profil le plus fort que la machine tient : GPU de 24 Go ou plus, GPU plus petit, processeur musclé, sinon base.
    Seuls comptent les profils réellement utilisables (mode et modèles présents)."""
    m = m or materiel()
    ordre = []
    if (m.get("vram_go") or 0) >= 24:
        ordre.append("gpu_haut")
    if m.get("vram_go"):
        ordre.append("gpu")
    if (m.get("coeurs") or 0) >= 8 and (m.get("ram_go") or 0) >= 16:
        ordre.append("cpu")
    ordre.append("base")
    for pid in ordre:
        if profil_disponible(PROFILS_PAR_ID[pid])[0]:
            return pid
    return "base"
