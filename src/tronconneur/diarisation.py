"""Diarisation par sherpa-onnx : segmentation pyannote 3.0 (ONNX) et plongements de locuteur, regroupement rapide.

Le nombre de locuteurs n'est pas imposé : un appel d'urgence en a souvent deux (appelant, opérateur) mais un tiers
(témoin, interprète, transfert) n'est pas rare ; le seuil de regroupement en décide.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .textes import Texte


@dataclass(frozen=True)
class Tour:
    start: float
    end: float
    locuteur: int


class Diariseur:
    def __init__(self, dossier_segmentation: Path, dossier_plongement: Path, seuil: float = 0.5,
                 threads: int = 4, provider: str = "cpu"):
        import sherpa_onnx
        cfg = sherpa_onnx.OfflineSpeakerDiarizationConfig(
            segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
                pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(
                    model=str(Path(dossier_segmentation) / "model.onnx")),
                num_threads=threads, provider=provider),
            embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                model=str(Path(dossier_plongement) / "model.onnx"), num_threads=threads, provider=provider),
            clustering=sherpa_onnx.FastClusteringConfig(num_clusters=-1, threshold=seuil),
            min_duration_on=0.3, min_duration_off=0.5)
        if not cfg.validate():
            raise RuntimeError(Texte("srv.diar.config", "configuration de diarisation invalide (modèles absents ?)"))
        self.sd = sherpa_onnx.OfflineSpeakerDiarization(cfg)
        self.sample_rate = self.sd.sample_rate

    def tours(self, x16k: np.ndarray) -> list[Tour]:
        if self.sample_rate != 16000:                                    # pragma: no cover - modèles 16 kHz
            raise RuntimeError(Texte("srv.diar.hz", "le modèle de segmentation attend {hz} Hz", hz=self.sample_rate))
        res = self.sd.process(np.ascontiguousarray(x16k, dtype=np.float32)).sort_by_start_time()
        return [Tour(round(r.start, 3), round(r.end, 3), int(r.speaker)) for r in res]
