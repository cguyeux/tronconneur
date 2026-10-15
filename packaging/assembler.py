"""Assemble l'archive distribuée : runtime d'un système (construit par la CI) + modèles + licences des modèles.

Objet : produire, pour chaque runtime reçu, `tronconneur-<version>-<plateforme>.zip` (pack portable, ≈ 3 Go) et, hors
macOS, `tronconneur-<version>-<plateforme>-pack-gpu.zip` (bibliothèques CUDA + modèles GPU), à décompresser par-dessus.
Les modèles sont stockés sans recompression (déjà denses). Tourne sur la machine qui détient `modeles/` (mp).
Vérifie les sha256 de chaque modèle contre son `.complet` avant de l'embarquer.
Usage : python packaging/assembler.py --modeles /data/.../modeles --runtime dist/x-runtime.zip [--gpu-lib dist/x-pack-gpu-lib.zip] --sortie dist/
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from tronconneur.catalogue import MODELES  # noqa: E402


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def verifier(d: Path) -> dict:
    info = json.loads((d / ".complet").read_text(encoding="utf-8"))
    for nom, h in info["sha256"].items():
        if sha256(d / nom) != h:
            raise SystemExit(f"sha256 faux : {d / nom}")
    return info


def recopier(src: zipfile.ZipFile, dst: zipfile.ZipFile) -> str:
    prefixe = src.namelist()[0].split("/")[0]
    for i in src.infolist():
        with src.open(i) as f:
            dst.writestr(i, f.read(), compress_type=zipfile.ZIP_DEFLATED)
    return prefixe


def ajouter_modeles(z: zipfile.ZipFile, prefixe: str, modeles: Path, pack: str, exclus: dict[str, str]) -> list[str]:
    ids = []
    for m in MODELES.values():
        if m.pack != pack:
            continue
        if m.id in exclus:
            print(f"modèle écarté : {m.id} ({exclus[m.id]}) ; ses options apparaîtront indisponibles")
            continue
        d = modeles / m.id
        if not (d / ".complet").exists():
            raise SystemExit(f"modèle absent ou incomplet : {d}")
        verifier(d)
        for f in sorted(d.iterdir()):
            if f.is_file():
                z.write(f, f"{prefixe}/modeles/{m.id}/{f.name}", compress_type=zipfile.ZIP_STORED)
        z.write(d / "LICENCE.txt", f"{prefixe}/LICENCES/modeles/{m.id}.txt", compress_type=zipfile.ZIP_DEFLATED)
        ids.append(m.id)
    return ids


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--modeles", required=True, type=Path)
    ap.add_argument("--runtime", required=True, type=Path)
    ap.add_argument("--gpu-lib", type=Path)
    ap.add_argument("--sortie", required=True, type=Path)
    ap.add_argument("--exclure", nargs=2, action="append", default=[], metavar=("ID", "MOTIF"),
                    help="écarter un modèle du catalogue, motif obligatoire (ex. conversion non vérifiée) ; "
                         "tout autre modèle absent reste une erreur")
    a = ap.parse_args()
    exclus = dict(a.exclure)
    inconnus = set(exclus) - set(MODELES)
    if inconnus:
        raise SystemExit(f"modèle inconnu du catalogue : {', '.join(sorted(inconnus))}")
    a.sortie.mkdir(parents=True, exist_ok=True)
    nom = a.runtime.name.removesuffix("-runtime.zip")
    final = a.sortie / f"{nom}.zip"
    with zipfile.ZipFile(a.runtime) as src, zipfile.ZipFile(final, "w", allowZip64=True) as z:
        prefixe = recopier(src, z)
        ids = ajouter_modeles(z, prefixe, a.modeles, "portable", exclus)
    print(f"{final} ({final.stat().st_size / 1e9:.2f} Go) : {', '.join(ids)}")
    if a.gpu_lib:
        gpu = a.sortie / f"{nom}-pack-gpu.zip"
        with zipfile.ZipFile(a.gpu_lib) as src, zipfile.ZipFile(gpu, "w", allowZip64=True) as z:
            prefixe = recopier(src, z)
            ids = ajouter_modeles(z, prefixe, a.modeles, "gpu", exclus)
        print(f"{gpu} ({gpu.stat().st_size / 1e9:.2f} Go) : {', '.join(ids)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
