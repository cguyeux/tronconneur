"""Prépare le répertoire `modeles/` embarqué dans l'archive, à partir du catalogue (`tronconneur.catalogue`).

Objet : télécharger chaque modèle à sa révision épinglée, convertir Whisper en CTranslate2 int8, poser à côté de chaque
modèle sa licence et ses sha256, puis un manifeste global. Machine de build seulement (réseau requis ; torch et
transformers requis pour la conversion int8). Aucune donnée d'appel n'est lue.
Entrées : le catalogue ; `--pack portable|gpu|tout`.
Sorties : `<dest>/<id>/` (fichiers, `LICENCE.txt`, `.complet` en JSON), `<dest>/MANIFESTE.json`.
Usage : python scripts/preparer_modeles.py --dest /data/.../modeles --pack tout [--seulement id1,id2]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from tronconneur.catalogue import MODELES, Modele  # noqa: E402


def modele_present(mid: str, racine: Path) -> bool:
    import os
    os.environ["TRONCONNEUR_MODELES"] = str(racine)
    from tronconneur import catalogue
    return catalogue.modele_present(mid)


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def telecharger(url: str, dest: Path) -> None:
    with urllib.request.urlopen(url) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)


def preparer_hf(m: Modele, d: Path) -> str:
    from huggingface_hub import hf_hub_download
    s = m.source
    for f in s["fichiers"]:                            # via le cache HF : rejouable hors ligne (HF_HUB_OFFLINE=1) une fois rempli
        shutil.copy2(hf_hub_download(s["repo"], f, revision=s["revision"]), d / Path(f).name)
    if s.get("convertir") == "fp16":                   # quantification int8 destructrice : conversion fp16 à la place
        import onnx
        for f in list(d.glob("*.onnx")):
            m16 = poids_fp16(onnx.load(str(f)))
            f.rename(f.with_name(f.stem + ".fp32.tmp"))
            onnx.save(m16, str(d / "model.onnx"))
            f.with_name(f.stem + ".fp32.tmp").rename(d.parent / f"{m.id}.source_fp32.onnx")   # gardé hors du modèle
    return s["revision"]


def poids_fp16(m):
    """Poids stockés en fp16, calcul resté en fp32 : chaque grand initialiseur flottant devient un tenseur fp16 suivi d'un
    `Cast` vers fp32. Le graphe garde ses types, donc ORT le charge sur n'importe quel processeur ; la taille est celle d'un
    fp16. `onnxconverter_common.float16.convert_float_to_float16` produit, lui, un graphe que ORT refuse de charger
    (types `Cast`/`Div` incohérents sur le XLM-R de bardsai, essai du 2026-10-21). Mesure : 157 empans sur 800 phrases,
    identiques au fp32 (rappel et précision 1,0, aucune phrase perdue)."""
    import numpy as np
    from onnx import TensorProto, helper, numpy_helper
    g, casts = m.graph, []
    for init in list(g.initializer):
        if init.data_type != TensorProto.FLOAT or int(np.prod(init.dims)) < 1024:
            continue
        a = numpy_helper.to_array(init)
        if np.abs(a).max() >= 6e4:                     # hors de la plage fp16 : laissé en fp32
            continue
        g.initializer.remove(init)
        g.initializer.append(numpy_helper.from_array(a.astype(np.float16), init.name + "__fp16"))
        casts.append(helper.make_node("Cast", [init.name + "__fp16"], [init.name], name="cast_" + init.name,
                                      to=TensorProto.FLOAT))
    for n in reversed(casts):                          # en tête de graphe : avant tout consommateur
        g.node.insert(0, n)
    return m


def preparer_url(m: Modele, d: Path) -> str:
    s = m.source
    with tempfile.TemporaryDirectory(dir=d.parent) as tmp:
        cible = Path(tmp) / Path(s["url"]).name
        telecharger(s["url"], cible)
        if s.get("archive") == "tar.bz2":
            with tarfile.open(cible, "r:bz2") as t:
                for mem in t.getmembers():
                    if mem.isfile() and Path(mem.name).name in s["garder"]:
                        with t.extractfile(mem) as src, open(d / Path(mem.name).name, "wb") as out:
                            shutil.copyfileobj(src, out)
        else:
            shutil.copy2(cible, d / s.get("nom", cible.name))
    return s["url"]


def preparer_ct2(m: Modele, d: Path) -> str:
    s = m.source
    d.rmdir()                                          # répertoire vide créé par preparer() ; le convertisseur l'exige absent
    cmd = ["ct2-transformers-converter", "--model", s["repo"], "--revision", s["revision"], "--output_dir", str(d),
           "--quantization", s["quantization"], "--copy_files", "tokenizer.json", "preprocessor_config.json"]
    subprocess.run(cmd, check=True)
    return s["revision"]


def preparer(m: Modele, dest: Path) -> dict:
    d = dest / m.id
    if modele_present(m.id, d.parent):
        print(f"= {m.id} déjà prêt")
        return json.loads((d / ".complet").read_text())
    if d.exists():                                     # essai interrompu : mis de côté, jamais effacé
        d.rename(d.with_name(f"{d.name}.incomplet_{int(time.time())}"))
    d.mkdir(parents=True)
    print(f"+ {m.id} ({m.source['type']})", flush=True)
    rev = {"hf": preparer_hf, "url": preparer_url, "ct2": preparer_ct2}[m.source["type"]](m, d)
    (d / "LICENCE.txt").write_text(
        f"{m.libelle}\nLicence : {m.licence}\nSource : {m.source.get('repo') or m.source.get('url')}\n"
        f"Révision : {rev}\n{('Attribution : ' + m.attribution) if m.attribution else ''}\n", encoding="utf-8")
    fichiers = {p.name: sha256(p) for p in sorted(d.iterdir()) if p.is_file() and p.name != ".complet"}
    info = {"id": m.id, "licence": m.licence, "revision": rev, "pack": m.pack,
            "taille_octets": sum((d / f).stat().st_size for f in fichiers), "sha256": fichiers}
    (d / ".complet").write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")
    return info


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", required=True, type=Path)
    ap.add_argument("--pack", choices=["portable", "gpu", "tout"], default="portable")
    ap.add_argument("--seulement", default="", help="identifiants séparés par des virgules")
    a = ap.parse_args()
    a.dest.mkdir(parents=True, exist_ok=True)
    voulus = {x for x in a.seulement.split(",") if x}
    infos = []
    for m in MODELES.values():
        if voulus and m.id not in voulus:
            continue
        if a.pack != "tout" and m.pack != a.pack:
            continue
        infos.append(preparer(m, a.dest))
    man = a.dest / "MANIFESTE.json"
    ancien = json.loads(man.read_text()) if man.exists() else {}
    ancien.update({i["id"]: i for i in infos})
    man.write_text(json.dumps(ancien, indent=1, ensure_ascii=False), encoding="utf-8")
    total = sum(i["taille_octets"] for i in ancien.values())
    print(f"{len(ancien)} modèles, {total / 1e9:.2f} Go -> {a.dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
