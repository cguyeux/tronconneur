"""Construit le runtime autonome du tronçonneur pour le système courant (Linux, Windows ou macOS), sans les modèles.

Objet : interpréteur relogeable (python-build-standalone via uv), dépendances installées dans `lib/` (`--target`, hors
ligne ensuite), code dans `app/`, lanceur du système, licences des bibliothèques ; puis test rapide et archive zip.
Avec `--pack-gpu` (Linux, Windows) : archive séparée des bibliothèques CUDA (cuBLAS 12, cuDNN 9) à décompresser par-dessus.
Tourne sur chaque système de la CI (GitHub Actions) ; réseau requis à la construction seulement.
Sorties : dist/tronconneur-<version>-<plateforme>-runtime.zip [, dist/tronconneur-<version>-<plateforme>-pack-gpu-lib.zip]
Usage : uv run python packaging/construire_runtime.py [--pack-gpu] [--python 3.12]
"""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
DIST = RACINE / "dist"
GPU_DEPS = ["nvidia-cublas-cu12>=12.4,<13", "nvidia-cudnn-cu12>=9.1,<10"]


def plateforme() -> str:
    m = platform.machine().lower().replace("amd64", "x86_64").replace("aarch64", "arm64")
    s = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    return f"{s}-{m}"


def lancer(cmd: list, **kw) -> None:
    print("+", " ".join(map(str, cmd)), flush=True)
    subprocess.run(list(map(str, cmd)), check=True, **kw)


def python_autonome(version: str, dest: Path) -> Path:
    tmp = DIST / "_pbs"
    lancer(["uv", "python", "install", version, "--install-dir", tmp, "--force"])
    cands = [p for p in tmp.iterdir() if p.is_dir() and p.name.startswith("cpython-") and not p.is_symlink()]
    if not cands:
        raise SystemExit("python-build-standalone introuvable après uv python install")
    shutil.copytree(sorted(cands)[-1], dest, symlinks=True)
    exe = dest / ("python.exe" if sys.platform == "win32" else "bin/python3")
    if not exe.exists():
        raise SystemExit(f"interpréteur absent : {exe}")
    return exe


def dependances() -> list[str]:
    """Versions figées par `uv.lock`, celles qui ont passé les tests : une archive construite plus tard (CI) ne doit pas
    embarquer une bibliothèque native plus récente jamais essayée. À défaut de verrou, les bornes de pyproject.toml."""
    if (RACINE / "uv.lock").exists():
        exige = DIST / "exigences.txt"
        lancer(["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--no-hashes", "--no-header",
                "--output-file", exige], cwd=RACINE)
        return ["-r", str(exige)]
    return tomllib.loads((RACINE / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]


def licences(lib: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for info in sorted(lib.glob("*.dist-info")):
        for f in list(info.glob("LICEN[CS]E*")) + list(info.glob("licenses/*")) + list(info.glob("COPYING*")):
            if f.is_file():
                shutil.copy2(f, dest / f"{info.name.split('-')[0]}__{f.name}")


def zipper(dossier: Path, archive: Path, prefixe: str, compresser: bool = True) -> None:
    """Zip en flux (fichiers lus par blocs, ZIP64 au besoin), droits Unix conservés (bit exécutable des lanceurs)."""
    mode = zipfile.ZIP_DEFLATED if compresser else zipfile.ZIP_STORED
    with zipfile.ZipFile(archive, "w", mode, compresslevel=6 if compresser else None, allowZip64=True) as z:
        for f in sorted(dossier.rglob("*")):
            if f.is_file():
                z.write(f, f"{prefixe}/{f.relative_to(dossier).as_posix()}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default="3.12")
    ap.add_argument("--pack-gpu", action="store_true")
    a = ap.parse_args()
    sys.path.insert(0, str(RACINE / "src"))
    from tronconneur import __version__
    plat = plateforme()
    nom = f"tronconneur-{__version__}-{plat}"
    base = DIST / nom
    if base.exists():
        raise SystemExit(f"{base} existe déjà : le déplacer avant de reconstruire")
    base.mkdir(parents=True)
    exe = python_autonome(a.python, base / "python")
    lancer(["uv", "pip", "install", "--python", exe, "--target", base / "lib", *dependances()])
    shutil.copytree(RACINE / "src" / "tronconneur", base / "app" / "tronconneur",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    lanceur = {"windows": "Lancer.bat", "macos": "Lancer.command"}.get(plat.split("-")[0], "lancer.sh")
    shutil.copy2(RACINE / "packaging" / "lanceurs" / lanceur, base / lanceur)
    shutil.copy2(RACINE / "packaging" / "LISEZMOI.html", base / "LISEZMOI.html")
    licences(base / "lib", base / "LICENCES" / "bibliotheques")
    (base / "modeles").mkdir()
    # tests rapides, sans réseau ni modèles : chaque bibliothèque native se charge depuis lib/ (c'est là que casse un
    # empaquetage : roue mal ciblée, DLL manquante), puis le runtime liste son catalogue. Mêmes conditions que le
    # lanceur : PYTHONPATH (que `-I` et `-E` ignoreraient), pas de site utilisateur, répertoire courant = le runtime ;
    # le test vérifie en plus que chaque module vient bien de lib/ ou app/ et non d'une installation de la machine.
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(base / "app"), str(base / "lib")]), PYTHONNOUSERSITE="1",
               HF_HUB_OFFLINE="1", TRONCONNEUR_RACINE=str(base))
    lancer([exe, "-c", "import pathlib, av, numpy, onnxruntime, ctranslate2, faster_whisper, sherpa_onnx, soundfile, "
                       "tokenizers, tronconneur\n"
                       "ici = pathlib.Path.cwd().resolve()\n"
                       "for m in (av, numpy, onnxruntime, ctranslate2, faster_whisper, sherpa_onnx, soundfile, "
                       "tokenizers, tronconneur):\n"
                       "    p = pathlib.Path(m.__file__).resolve()\n"
                       "    assert p.is_relative_to(ici / 'lib') or p.is_relative_to(ici / 'app'), f'{m.__name__} : {p}'\n"
                       "print('bibliothèques natives : ok', av.__version__, onnxruntime.__version__, "
                       "ctranslate2.__version__)"], env=env, cwd=base)
    lancer([exe, "-m", "tronconneur", "modeles"], env=env, cwd=base)
    zipper(base, DIST / f"{nom}-runtime.zip", nom)
    print(f"runtime : {DIST / f'{nom}-runtime.zip'}")
    if a.pack_gpu:
        if plat.startswith("macos"):
            raise SystemExit("pas de pack GPU sous macOS (pas de CUDA)")
        gpu = DIST / f"{nom}-pack-gpu-lib"
        lancer(["uv", "pip", "install", "--python", exe, "--target", gpu / "lib", "--no-deps", *GPU_DEPS])
        licences(gpu / "lib", gpu / "LICENCES" / "bibliotheques-gpu")
        zipper(gpu, DIST / f"{nom}-pack-gpu-lib.zip", nom)
        print(f"pack GPU (bibliothèques) : {DIST / f'{nom}-pack-gpu-lib.zip'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
