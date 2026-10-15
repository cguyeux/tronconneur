"""Équivalence entre GLiNER d'origine (paquet `gliner`, torch) et l'exécuteur ONNX du tronçonneur (`gliner_onnx.py`).

Objet : vérifier que l'exécuteur sans torch rend les mêmes empans que GLiNER, et choisir la variante ONNX embarquée
(fp32, fp16, int8 quantifiée par nos soins) qui garde la décision « le tronçon contient-il un identifiant » identique.
Entrées : un fichier `iappels-textes/1` (JSONL, champ `text`), découpé en phrases pour imiter des tronçons ; des
fichiers ONNX à comparer. Machine de build seulement (torch requis).
Sorties : tableau d'accord par variante (empans, décision par phrase, écart de score), JSON optionnel.
Usage : python scripts/equivalence_gliner.py --textes simsamu-hyp-natif.jsonl --dossier <modele gliner> \
          --onnx fp32=<a.onnx> --onnx int8=<b.onnx> [--json sortie.json]
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from tronconneur.gliner_onnx import GlinerOnnx  # noqa: E402
from tronconneur.identifiants import DEFAUT, GLINER_LABELS  # noqa: E402


def phrases(fichier: Path, n_max: int) -> list[str]:
    out = []
    for ligne in fichier.read_text(encoding="utf-8").splitlines():
        texte = json.loads(ligne)["text"]
        for p in re.split(r"(?<=[.?!])\s+", texte):
            if len(p.split()) >= 4:
                out.append(p.strip())
    return out[:n_max]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--textes", required=True, type=Path)
    ap.add_argument("--dossier", required=True, type=Path, help="modèle ONNX de référence (tokenizer, config)")
    ap.add_argument("--onnx", action="append", default=[], help="nom=chemin.onnx, répétable")
    ap.add_argument("--repo", default="urchade/gliner_multi_pii-v1")
    ap.add_argument("--seuil", type=float, default=0.3)
    ap.add_argument("--n", type=int, default=800)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    labels = [lab for c in DEFAUT for lab in GLINER_LABELS[c]]
    textes = phrases(a.textes, a.n)
    print(f"{len(textes)} phrases, {len(labels)} étiquettes, seuil {a.seuil}")

    from gliner import GLiNER
    ref_m = GLiNER.from_pretrained(a.repo)
    t0 = time.time()
    ref = [{(e["start"], e["end"], e["label"]) for e in ref_m.predict_entities(t, labels, threshold=a.seuil)}
           for t in textes]
    t_ref = time.time() - t0
    resultats = {"n_phrases": len(textes), "seuil": a.seuil, "torch_s": round(t_ref, 1), "variantes": {}}
    for spec in a.onnx:
        nom, chemin = spec.split("=", 1)
        with tempfile.TemporaryDirectory(dir=a.dossier.parent) as tmp:
            for f in a.dossier.iterdir():
                if f.suffix != ".onnx":
                    shutil.copy2(f, Path(tmp) / f.name)
            shutil.copy2(chemin, Path(tmp) / "model.onnx")
            g = GlinerOnnx(Path(tmp))
            t0 = time.time()
            hyp = [{(e.start, e.end, e.label) for e in g.predire(t, labels, a.seuil)} for t in textes]
            dt = time.time() - t0
        commun = sum(len(r & h) for r, h in zip(ref, hyp))
        n_ref, n_hyp = sum(map(len, ref)), sum(map(len, hyp))
        decision = sum(bool(r) == bool(h) for r, h in zip(ref, hyp)) / len(textes)
        fuites = sum(bool(r) and not h for r, h in zip(ref, hyp))
        v = {"empans_ref": n_ref, "empans_onnx": n_hyp, "rappel_vs_torch": round(commun / max(n_ref, 1), 4),
             "precision_vs_torch": round(commun / max(n_hyp, 1), 4), "accord_decision": round(decision, 4),
             "phrases_perdues": fuites, "taille_mo": round(Path(chemin).stat().st_size / 1e6), "duree_s": round(dt, 1)}
        resultats["variantes"][nom] = v
        print(f"{nom:10} {v}")
    if a.json:
        a.json.write_text(json.dumps(resultats, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
