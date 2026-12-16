"""Exécuteur GLiNER (modèle à empans, `span_mode: markerV0`) sur ONNX Runtime, sans torch ni paquet `gliner`.

Il reproduit le prétraitement et le décodage du paquet `gliner` (et de gliner.js, qui consomme les mêmes exports
`onnx-community/*`) :
- découpage du texte en mots par l'expression `\\w+(?:[-_]\\w+)*|\\S` (WhitespaceTokenSplitter) ;
- prompt `<<ENT>> étiquette1 <<ENT>> étiquette2 … <<SEP>>` placé devant les mots, chaque étiquette comptant pour un
  seul mot pré-découpé ;
- `words_mask` : rang (à partir de 1) du mot de texte sur le premier sous-jeton de chaque mot, 0 ailleurs ;
- empans (i, i + k) pour k < `max_width`, masqués s'ils dépassent le texte ;
- sigmoïde des logits, seuil, puis décodage glouton sans chevauchement (`flat_ner`), par score décroissant.
L'équivalence avec le GLiNER d'origine se contrôle par `scripts/equivalence_gliner.py`.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .textes import Texte

MOT = re.compile(r"\w+(?:[-_]\w+)*|\S")


@dataclass(frozen=True)
class Empan:
    start: int
    end: int
    label: str
    score: float
    texte: str


def mots(texte: str) -> list[tuple[str, int, int]]:
    return [(m.group(), m.start(), m.end()) for m in MOT.finditer(texte)]


class GlinerOnnx:
    def __init__(self, dossier: Path, threads: int = 0, providers: list[str] | None = None):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        dossier = Path(dossier)
        cfg = json.loads((dossier / "gliner_config.json").read_text(encoding="utf-8"))
        self.max_width = int(cfg.get("max_width", 12))
        self.max_len = int(cfg.get("max_len", 384))
        self.ent_token = cfg.get("ent_token", "<<ENT>>")
        self.sep_token = cfg.get("sep_token", "<<SEP>>")
        self.tok = Tokenizer.from_file(str(dossier / "tokenizer.json"))
        self.tok.no_truncation()
        self.tok.no_padding()
        onnx = sorted(dossier.glob("*.onnx"))
        if not onnx:
            raise FileNotFoundError(Texte("srv.onnx_absent", "aucun fichier .onnx dans {dossier}", dossier=dossier))
        opts = ort.SessionOptions()
        if threads:
            opts.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(onnx[0]), sess_options=opts,
                                         providers=providers or ["CPUExecutionProvider"])
        self.entrees = {i.name for i in self.sess.get_inputs()}

    def _entrees(self, ws: list[str], etiquettes: list[str]) -> dict[str, np.ndarray]:
        prompt = []
        for e in etiquettes:
            prompt += [self.ent_token, e]
        prompt.append(self.sep_token)
        enc = self.tok.encode(prompt + ws, is_pretokenized=True, add_special_tokens=True)
        word_ids = enc.word_ids
        n_prompt = len(prompt)
        masque, prec = [], None
        for w in word_ids:
            if w is None:
                masque.append(0)
            elif w != prec:
                masque.append(w - n_prompt + 1 if w >= n_prompt else 0)
            else:
                masque.append(0)
            prec = w
        n = len(ws)
        span_idx = np.array([[i, i + k] for i in range(n) for k in range(self.max_width)], dtype=np.int64)
        span_mask = np.array([i + k < n for i in range(n) for k in range(self.max_width)], dtype=bool)
        d = {
            "input_ids": np.array([enc.ids], dtype=np.int64),
            "attention_mask": np.array([enc.attention_mask], dtype=np.int64),
            "words_mask": np.array([masque], dtype=np.int64),
            "text_lengths": np.array([[n]], dtype=np.int64),
            "span_idx": span_idx[None],
            "span_mask": span_mask[None],
        }
        return {k: v for k, v in d.items() if k in self.entrees}

    def predire(self, texte: str, etiquettes: list[str], seuil: float = 0.3) -> list[Empan]:
        """Empans détectés dans `texte` ; un texte de plus de `max_len` mots est traité par blocs."""
        tous = mots(texte)
        out: list[Empan] = []
        for b in range(0, max(len(tous), 1), self.max_len):
            bloc = tous[b:b + self.max_len]
            if bloc:
                out += self._predire_bloc(texte, bloc, etiquettes, seuil)
        return out

    def _predire_bloc(self, texte, bloc, etiquettes, seuil) -> list[Empan]:
        ws = [w for w, _, _ in bloc]
        logits = self.sess.run(None, self._entrees(ws, etiquettes))[0][0]        # (n_mots, max_width, n_classes)
        probs = 1.0 / (1.0 + np.exp(-logits))
        n = len(ws)
        cands = []
        for i, k, c in zip(*np.nonzero(probs > seuil)):
            if i + k < n and c < len(etiquettes):
                cands.append((float(probs[i, k, c]), int(i), int(i + k), int(c)))
        cands.sort(key=lambda t: -t[0])
        pris: list[tuple[int, int]] = []
        out = []
        for score, i, j, c in cands:
            if any(not (j < a or i > b) for a, b in pris):
                continue
            pris.append((i, j))
            s, e = bloc[i][1], bloc[j][2]
            out.append(Empan(s, e, etiquettes[c], round(score, 4), texte[s:e]))
        return sorted(out, key=lambda x: x.start)
