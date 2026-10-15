"""Inventaire du répertoire source : fichiers audio, dédoublonnage par contenu, identifiants `x` stables."""
from __future__ import annotations

import hashlib
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .audio import EXTENSIONS


@dataclass
class Source:
    x: int
    chemin: str                 # chemin absolu
    relatif: str                # chemin relatif au répertoire source, en barres obliques
    sha256: str
    ext: str                    # extension d'origine, sans point, en minuscules
    taille: int
    doublons: list[str] = field(default_factory=list)

    def dict(self) -> dict:
        return asdict(self)


def sha256(chemin: Path) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def cle_tri(relatif: str) -> str:
    return unicodedata.normalize("NFC", relatif).casefold()


def lister(source: Path) -> list[Path]:
    source = Path(source)
    if not source.is_dir():
        raise NotADirectoryError(f"répertoire source introuvable : {source}")
    fichiers = [p for p in source.rglob("*")
                if p.suffix.lower() in EXTENSIONS and not any(part.startswith(".") for part in p.relative_to(source).parts)
                and p.is_file()]
    return sorted(fichiers, key=lambda p: cle_tri(p.relative_to(source).as_posix()))


def inventorier(source: Path, progression=None) -> list[Source]:
    """Liste triée par chemin relatif ; un fichier de contenu identique à un précédent est rattaché comme doublon et ne
    reçoit pas d'identifiant. Les identifiants commencent à 1."""
    source = Path(source).resolve()
    fichiers = lister(source)
    vus: dict[str, Source] = {}
    out: list[Source] = []
    for i, p in enumerate(fichiers):
        h = sha256(p)
        rel = p.relative_to(source).as_posix()
        if h in vus:
            vus[h].doublons.append(rel)
        else:
            s = Source(x=len(out) + 1, chemin=str(p), relatif=rel, sha256=h, ext=p.suffix.lower().lstrip("."),
                       taille=p.stat().st_size)
            vus[h] = s
            out.append(s)
        if progression:
            progression(i + 1, len(fichiers), rel)
    return out
