"""Whisper (CTranslate2, faster-whisper) pour l'identification de langue et la transcription des tronçons.

Identification de langue : la parole utile de l'appel (VAD interne de faster-whisper, réglages par défaut, utilisée
SEULEMENT pour choisir les fenêtres) est découpée en fenêtres de 30 s, jusqu'à `n_fenetres` réparties sur l'appel ; les
distributions de langue de Whisper sont moyennées, restreintes aux langues retenues puis renormalisées. Une langue
n'est attribuée que si la masse des langues retenues et la probabilité renormalisée dépassent leurs seuils ; sinon
l'appel va en « autre ». faster-whisper seul s'arrête au premier segment confiant et ne rend que ses probabilités,
d'où cette moyenne maison.

Transcription : `vad_filter=False` (le VAD par défaut perd du contenu sur l'audio téléphonique bruité, piège documenté
du portefeuille IAppels), `condition_on_previous_text=False`, mots horodatés pour la confiance. Un tronçon est marqué
halluciné s'il est vide, répétitif (taux de compression > 2,4), probablement silencieux, ou s'il reproduit une
formule de sous-titrage connue des hallucinations de Whisper.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import numpy as np

from .audio import SR
from .langues import AUTRE

FENETRE_S = 30
HALLUCINATIONS = [
    "sous-titres réalisés par la communauté d'amara.org", "sous-titrage st' 501", "sous-titrage st'501",
    "merci d'avoir regardé", "abonnez-vous", "sous-titres par", "sous-titrage société radio-canada",
    "thank you for watching", "thanks for watching", "subtitles by", "please subscribe",
    "untertitel im auftrag des zdf", "untertitelung", "untertitel von",
    "sottotitoli creati dalla comunità amara.org", "sottotitoli a cura di",
    "subtítulos realizados por la comunidad de amara.org", "subtítulos por",
    "legendas pela comunidade amara.org", "obrigado por assistir", "inscreva-se no canal", "legendado por",
    "napisy stworzone przez społeczność amara.org", "napisy wykonane przez",
    "субтитры сделал", "редактор субтитров", "субтитры создавал",
    "اشتركوا في القناة", "ترجمة نانسي قنقر",
]


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFC", t).casefold().replace("’", "'")
    return re.sub(r"\s+", " ", t).strip(" .!?…")


class Whisper:
    def __init__(self, dossier: Path, device: str = "cpu", compute_type: str = "int8", threads: int = 0,
                 beam_size: int = 5):
        from faster_whisper import WhisperModel
        self.modele = WhisperModel(str(dossier), device=device, compute_type=compute_type, cpu_threads=threads,
                                   num_workers=1, local_files_only=True)
        self.beam_size = beam_size

    # ---------- identification de langue ----------
    def probas_langue(self, x16k: np.ndarray, n_fenetres: int = 3) -> dict[str, float]:
        from faster_whisper.vad import VadOptions, collect_chunks, get_speech_timestamps
        x = np.asarray(x16k, dtype=np.float32)
        try:
            morceaux, _ = collect_chunks(x, get_speech_timestamps(x, VadOptions()))
            parole = np.concatenate(morceaux) if morceaux else x
        except Exception:
            parole = x
        if len(parole) < SR:                                   # moins d'une seconde de parole détectée
            parole = x
        n = FENETRE_S * SR
        nb = max(1, min(n_fenetres, int(np.ceil(len(parole) / n))))
        debuts = [0] if nb == 1 else [int(i * (len(parole) - n) / (nb - 1)) for i in range(nb)]
        cumul: dict[str, float] = {}
        for d in debuts:
            fen = parole[max(0, d): max(0, d) + n]
            _, _, toutes = self.modele.detect_language(audio=fen, vad_filter=False, language_detection_segments=1)
            for code, p in toutes:
                cumul[code] = cumul.get(code, 0.0) + p / len(debuts)
        return cumul

    def identifier(self, x16k: np.ndarray, langues: list[str], *, seuil: float = 0.5, seuil_masse: float = 0.3,
                   n_fenetres: int = 3) -> dict:
        return decider_langue(self.probas_langue(x16k, n_fenetres), langues, seuil=seuil, seuil_masse=seuil_masse)

    # ---------- transcription ----------
    def transcrire(self, x16k: np.ndarray, langue: str | None) -> dict:
        segs, info = self.modele.transcribe(
            np.asarray(x16k, dtype=np.float32), language=None if langue in (None, AUTRE) else langue,
            beam_size=self.beam_size, vad_filter=False, condition_on_previous_text=False, word_timestamps=True)
        segs = list(segs)
        texte = " ".join(s.text.strip() for s in segs).strip()
        mots = [(w.word.strip(), round(w.start, 2), round(w.end, 2), round(w.probability, 3))
                for s in segs for w in (s.words or [])]
        conf = float(np.mean([m[3] for m in mots])) if mots else 0.0
        r = {"texte": texte, "langue_asr": info.language, "confiance": round(conf, 3),
             "avg_logprob": round(min((s.avg_logprob for s in segs), default=0.0), 3),
             "no_speech_prob": round(max((s.no_speech_prob for s in segs), default=1.0), 3),
             "compression_ratio": round(max((s.compression_ratio for s in segs), default=0.0), 3),
             "mots": mots}
        r["hallucination"] = motif_hallucination(r)
        return r


def decider_langue(probas: dict[str, float], langues: list[str], *, seuil: float = 0.5,
                   seuil_masse: float = 0.3) -> dict:
    """Restreint la distribution de Whisper aux langues retenues ; « autre » si la masse retenue ou la probabilité
    renormalisée de la meilleure langue est sous son seuil."""
    masse = sum(probas.get(c, 0.0) for c in langues)
    restreintes = {c: (probas.get(c, 0.0) / masse if masse > 0 else 0.0) for c in langues}
    meilleure = max(restreintes, key=restreintes.get)
    top_brut = sorted(probas.items(), key=lambda kv: -kv[1])[:3]
    langue = meilleure if (masse >= seuil_masse and restreintes[meilleure] >= seuil) else AUTRE
    return {"langue": langue, "confiance": round(restreintes[meilleure], 4), "masse_retenue": round(masse, 4),
            "candidate": meilleure, "top_brut": [(c, round(p, 4)) for c, p in top_brut],
            "probas": {c: round(p, 4) for c, p in restreintes.items()}}


def motif_hallucination(r: dict) -> str | None:
    t = _norm(r.get("texte", ""))
    if not re.search(r"\w", t):
        return "vide"
    if r.get("compression_ratio", 0) > 2.4:
        return "repetition"
    if r.get("no_speech_prob", 0) > 0.6 and r.get("avg_logprob", 0) < -1.0:
        return "silence_probable"
    for h in HALLUCINATIONS:
        if h in t:
            return "formule_de_sous_titrage"
    return None
