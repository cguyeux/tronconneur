"""Liste de termes à bannir propre à un site (P1.38) : noms de bâtiments, de personnes, éléments de sécurité que le
producteur ne veut voir dans aucun tronçon versé au corpus (demande du CERN, visio IWAIDJA du 2026-11-27).

Le fichier est un texte UTF-8, un terme par ligne ; `#` ouvre un commentaire, les lignes vides sont ignorées. Un terme peut
compter plusieurs mots (« bâtiment 40 », « Saint-Genis-Pouilly »). Tout tronçon dont le transcrit contient un terme est
écarté en entier, comme pour une règle déterministe (classe C : jamais repêchable).

Comparaison tolérante, parce que l'ASR déforme les noms propres : accents, casse, ponctuation et espaces sont ignorés
(« Saint-Genis » = « saint genis » = « SaintGenis »), puis le terme est comparé à une fenêtre de mots du transcrit à une
distance d'édition bornée par sa longueur (aucune faute sous 5 lettres, une de 5 à 11, deux dès 12 ; une transposition
compte pour une). Les chiffres ne se tolèrent pas : « bâtiment 41 » n'est pas « bâtiment 40 ». Dans le doute, détecter : une fausse alerte coûte un tronçon écarté, une fuite coûte un nom sorti du site.

Le contenu du fichier n'entre jamais dans le manifeste d'une cible (il porte des noms de personnes et d'éléments de
sécurité) : seule son empreinte SHA-256 y figure, de quoi rejouer la décision quand la liste change.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .regles import Detection
from .textes import Texte

LONGUEUR_MIN = 3             # un terme plus court (« le », « de ») écarterait la moitié des tronçons : refusé à la lecture
_MOT = re.compile(r"\w+", re.UNICODE)


def normaliser(texte: str) -> str:
    """Minuscules, sans accents, mots séparés par une espace : la forme sur laquelle on compare."""
    s = unicodedata.normalize("NFKD", texte.casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(_MOT.findall(s))


def tolerance(n_lettres: int) -> int:
    """Nombre d'éditions admises selon la longueur du terme (lettres seules) : 0 sous 5, 1 de 5 à 11, 2 dès 12. Deux
    éditions sur 9 à 11 lettres prenaient « personne » pour « Versonnex » (mesure P1.38, lot SDIS 01)."""
    return 0 if n_lettres < 5 else 1 if n_lettres < 12 else 2


def distance(a: str, b: str, limite: int) -> int:
    """Distance d'édition (insertion, suppression, substitution, transposition de deux lettres voisines) ; `limite + 1`
    dès qu'elle dépasse `limite`."""
    if abs(len(a) - len(b)) > limite:
        return limite + 1
    prec2, prec = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cour = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cour[j] = min(prec[j] + 1, cour[j - 1] + 1, prec[j - 1] + (ca != cb))
            if prec2 is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cour[j] = min(cour[j], prec2[j - 2] + 1)
        if min(cour) > limite:
            return limite + 1
        prec2, prec = prec, cour
    return prec[-1]


def _chiffres(texte: str) -> str:
    return re.sub(r"\D", "", texte)


@dataclass(frozen=True)
class Terme:
    brut: str
    mots: tuple[str, ...]

    @property
    def colle(self) -> str:
        return "".join(self.mots)


class Termes:
    """Liste de termes d'un site et sa recherche dans un transcrit."""

    def __init__(self, lignes: list[str]):
        vus, self.termes = set(), []
        for brut in lignes:
            mots = tuple(normaliser(brut).split())
            if not mots or mots in vus:
                continue
            if len("".join(mots)) < LONGUEUR_MIN:
                raise ValueError(Texte("srv.termes.court", "terme trop court (au moins {min} lettres) : {terme}",
                                       min=LONGUEUR_MIN, terme=repr(brut)))
            vus.add(mots)
            self.termes.append(Terme(brut.strip(), mots))
        self.empreinte = hashlib.sha256("\n".join(sorted(" ".join(t.mots) for t in self.termes)).encode()).hexdigest()

    @classmethod
    def lire(cls, chemin: str | Path) -> "Termes":
        chemin = Path(chemin)
        try:
            texte = chemin.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            raise ValueError(Texte("srv.termes.illisible", "liste de termes illisible ({chemin}) : {erreur}", chemin=chemin,
                                   erreur=str(e))) from e
        lignes = []
        for n, ligne in enumerate(texte.splitlines(), 1):
            ligne = ligne.split("#", 1)[0].strip()
            if not ligne:
                continue
            try:
                Termes([ligne])
            except ValueError as e:
                raise ValueError(Texte("srv.termes.ligne", "{chemin}, ligne {n} : {erreur}", chemin=chemin, n=n, erreur=e.args[0])) from e
            lignes.append(ligne)
        return cls(lignes)

    def __len__(self) -> int:
        return len(self.termes)

    def detecter(self, texte: str) -> list[Detection]:
        """Une détection par occurrence, sur l'empan du transcrit d'origine ; deux occurrences qui se chevauchent
        (deux termes voisins, un terme et sa variante) ne laissent que la plus proche, puis la plus longue."""
        mots = [(normaliser(m.group()), m.start(), m.end()) for m in _MOT.finditer(texte)]
        mots = [(w, s, e) for w, s, e in mots if w]
        if not mots or not self.termes:
            return []
        trouvees: list[tuple[int, int, int, int, Terme]] = []         # (écart, -longueur, début, fin, terme)
        for t in self.termes:
            cible = t.colle
            tol = tolerance(len(cible))
            chiffres = _chiffres(cible)
            n = len(t.mots)
            for k in {max(1, n - 1), n, n + 1}:
                for i in range(len(mots) - k + 1):
                    fenetre = mots[i:i + k]
                    colle = "".join(w.replace(" ", "") for w, _, _ in fenetre)
                    if _chiffres(colle) != chiffres:
                        continue
                    d = distance(colle, cible, tol)
                    if d <= tol:
                        trouvees.append((d, -(fenetre[-1][2] - fenetre[0][1]), fenetre[0][1], fenetre[-1][2], t))
        trouvees.sort(key=lambda x: x[:4])                           # sans comparer les objets Terme entre eux
        retenues: list[tuple[int, int, Terme]] = []
        for _, _, s, e, t in trouvees:
            if all(e <= s2 or s >= e2 for s2, e2, _ in retenues):
                retenues.append((s, e, t))
        return [Detection("terme", s, e, texte[s:e], source="termes", label="terme:site") for s, e, _ in sorted(retenues)]
