"""Bibliothèques CUDA du pack GPU (roues pip `nvidia-cublas-cu12`, `nvidia-cudnn-cu12`) : préchargement et diagnostic.

CTranslate2 (Whisper) charge cuBLAS 12 et cuDNN 9 à l'exécution. Le pack GPU les dépose sous `lib/nvidia/*/lib` (Linux)
ou `lib/nvidia/*/bin` (Windows) ; sans installation système, il faut les rendre visibles AVANT le premier appel :
préchargement global par ctypes sous Linux, `os.add_dll_directory` et PATH sous Windows. Une carte vue par le pilote
ne suffit pas : le mode GPU n'est déclaré disponible que si ces bibliothèques se chargent.
"""
from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

from .textes import Texte

_FAIT = False


def dossiers_nvidia() -> list[Path]:
    out = []
    for base in map(Path, sys.path):
        n = base / "nvidia"
        if n.is_dir():
            for sous in sorted(n.iterdir()):
                for d in (sous / "lib", sous / "bin"):
                    if d.is_dir():
                        out.append(d)
    return out


def precharger() -> list[str]:
    """Rend visibles les bibliothèques NVIDIA embarquées ; rend la liste des bibliothèques chargées."""
    global _FAIT
    charges: list[str] = []
    if _FAIT:
        return charges
    _FAIT = True
    dossiers = dossiers_nvidia()
    if sys.platform == "win32":
        for d in dossiers:
            try:
                os.add_dll_directory(str(d))
            except OSError:
                pass
        os.environ["PATH"] = os.pathsep.join(map(str, dossiers)) + os.pathsep + os.environ.get("PATH", "")
        return [str(d) for d in dossiers]
    if sys.platform.startswith("linux"):
        # ordre : cuBLASLt avant cuBLAS, cœur de cuDNN avant ses sous-bibliothèques
        prio = lambda p: (0 if "cublasLt" in p.name else 1 if "cublas" in p.name else 2 if p.name.startswith("libcudnn.so") else 3)  # noqa: E731
        libs = sorted((f for d in dossiers for f in d.glob("*.so*") if f.is_file()), key=prio)
        for f in libs:
            try:
                ctypes.CDLL(str(f), mode=ctypes.RTLD_GLOBAL)
                charges.append(f.name)
            except OSError:
                pass
    return charges


def bibliotheques_presentes() -> tuple[bool, str]:
    precharger()
    noms = {"linux": ("libcublas.so.12", "libcudnn.so.9"), "win32": ("cublas64_12.dll", "cudnn64_9.dll")}
    cle = "win32" if sys.platform == "win32" else "linux"
    manquants = []
    for n in noms[cle]:
        try:
            ctypes.CDLL(n) if cle == "linux" else ctypes.WinDLL(n)       # type: ignore[attr-defined]
        except OSError:
            manquants.append(n)
    if manquants:
        return False, Texte("srv.cuda.absentes", "bibliothèques CUDA absentes ({noms}) : installer le pack GPU", noms=", ".join(manquants))
    return True, Texte("srv.cuda.ok", "cuBLAS 12 et cuDNN 9 chargés")
