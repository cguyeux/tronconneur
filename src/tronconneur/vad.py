"""Détection d'activité vocale : Silero v6 (ONNX Runtime) ou énergie, et seuillage à hystérésis.

`probs_to_segments` et la boucle d'inférence Silero sont copiés du banc IAppels
(`iappels/bench/src/iappels_bench/adapters/onnx_silero.py`, 2026-10-14), sans dépendance à ce paquet ; seul le
rééchantillonnage passe par PyAV au lieu de scipy. Le réglage « haut rappel » (8 kHz, seuil 0,15, silence minimal
0,6 s, marge 0,2 s) est celui que le banc a mesuré comme perdant le moins de parole sur canal téléphonique (P13.23).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np

from .audio import SR, reechantillonner

WINDOW = {16000: 512, 8000: 256}
CONTEXT = {16000: 64, 8000: 32}


@dataclass(frozen=True)
class Segment:
    start: float
    end: float


def probs_to_segments(probs: Sequence[float], frame_s: float, *, threshold: float = 0.5,
                      neg_threshold: float | None = None, min_speech_s: float = 0.25, min_silence_s: float = 0.1,
                      pad_s: float = 0.03, duration_s: float | None = None) -> list[Segment]:
    """Seuillage à hystérésis (copie du banc). La parole commence à la première trame >= `threshold` et s'arrête quand la
    probabilité reste < `neg_threshold` (défaut `threshold - 0,15`, plancher 0,01) pendant `min_silence_s` ; une parole
    plus courte que `min_speech_s` est écartée, puis chaque segment est élargi de `pad_s` et les segments jointifs sont
    fusionnés."""
    if neg_threshold is None:
        neg_threshold = max(threshold - 0.15, 0.01)
    segs: list[list[float]] = []
    debut: float | None = None
    silence_depuis: float | None = None
    for i, p in enumerate(probs):
        t = i * frame_s
        if p >= threshold:
            if debut is None:
                debut = t
            silence_depuis = None
        elif p < neg_threshold and debut is not None:
            if silence_depuis is None:
                silence_depuis = t
            if t + frame_s - silence_depuis >= min_silence_s - 1e-9:
                segs.append([debut, silence_depuis])
                debut = silence_depuis = None
        elif debut is not None and p >= neg_threshold:
            silence_depuis = None
    if debut is not None:
        segs.append([debut, len(probs) * frame_s if silence_depuis is None else silence_depuis])
    segs = [s for s in segs if s[1] - s[0] >= min_speech_s - 1e-9]
    fin_max = duration_s if duration_s is not None else len(probs) * frame_s
    out: list[Segment] = []
    for a, b in segs:
        a, b = max(0.0, a - pad_s), min(fin_max, b + pad_s)
        if out and a <= out[-1].end + 1e-9:
            out[-1] = Segment(out[-1].start, max(out[-1].end, b))
        else:
            out.append(Segment(a, b))
    return [Segment(round(s.start, 4), round(s.end, 4)) for s in out]


class SileroVAD:
    def __init__(self, dossier_modele: Path, rate: int = 16000, threads: int | None = None):
        if rate not in WINDOW:
            raise ValueError("Silero lit 8000 ou 16000 Hz")
        import onnxruntime as ort
        opts = ort.SessionOptions()
        if threads:
            opts.intra_op_num_threads = opts.inter_op_num_threads = threads
        self.rate = rate
        self.sess = ort.InferenceSession(str(Path(dossier_modele) / "silero_vad.onnx"), sess_options=opts,
                                         providers=["CPUExecutionProvider"])

    @property
    def frame_s(self) -> float:
        return WINDOW[self.rate] / self.rate

    def probas(self, x16k: np.ndarray) -> list[float]:
        """Probabilité de parole par fenêtre de 32 ms, sur un signal mono 16 kHz."""
        x = reechantillonner(x16k, SR, self.rate) if self.rate != SR else np.asarray(x16k, np.float32)
        w, c = WINDOW[self.rate], CONTEXT[self.rate]
        n = max(1, -(-len(x) // w))
        x = np.pad(x, (0, n * w - len(x)))
        state = np.zeros((2, 1, 128), np.float32)
        ctx = np.zeros((1, c), np.float32)
        sr = np.array(self.rate, np.int64)
        probs = []
        for i in range(n):
            inp = np.concatenate([ctx, x[None, i * w:(i + 1) * w]], axis=1)
            out, state = self.sess.run(None, {"input": inp, "state": state, "sr": sr})
            ctx = inp[:, -c:]
            probs.append(float(out[0, 0]))
        return probs


def probas_energie(x16k: np.ndarray, frame_s: float = 0.032) -> list[float]:
    """Pseudo-probabilité de parole par l'énergie : 0 au plancher de bruit (10e centile), 1 à 12 dB au-dessus.
    Dernier recours sans modèle ; ne distingue pas la parole d'un bruit fort."""
    n = int(SR * frame_s)
    m = len(x16k) // n
    if m == 0:
        return []
    trames = x16k[: m * n].reshape(m, n)
    db = 10 * np.log10(np.mean(trames ** 2, axis=1) + 1e-10)
    plancher = np.percentile(db, 10)
    return [float(v) for v in np.clip((db - plancher - 3) / 9, 0, 1)]
