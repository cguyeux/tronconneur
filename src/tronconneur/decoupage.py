"""Découpage d'un appel en tronçons de la taille d'une phrase, à partir de la parole (VAD), des tours de parole
(diarisation) ou des deux. Logique pure, sans modèle.

Règles :
1. unités : segments de parole (VAD), tours de parole (diarisation), ou tours restreints à la parole (les deux) ;
2. une unité plus longue que `max_s` est coupée au creux de la probabilité de parole (ou de l'énergie), jamais à moins
   de `min_s` d'un bord ;
3. une unité plus courte que `min_s` est fusionnée avec sa voisine du même locuteur si l'écart est d'au plus
   `ecart_fusion_s` et que le tout reste sous `max_s` (Whisper hallucine sur les fragments très courts) ;
4. ce qui reste sous `garde_min_s` est écarté (un « oui » isolé ne sert ni au corpus ni à la validation).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass
class Unite:
    start: float
    end: float
    locuteur: int | None = None

    @property
    def duree(self) -> float:
        return self.end - self.start


def unites(mode: str, parole: Sequence | None, tours: Sequence | None) -> list[Unite]:
    if mode == "vad":
        return [Unite(s.start, s.end) for s in parole or []]
    if mode == "diarisation":
        return [Unite(t.start, t.end, t.locuteur) for t in tours or []]
    if mode == "les_deux":
        out = []
        for t in tours or []:
            for s in parole or []:
                a, b = max(t.start, s.start), min(t.end, s.end)
                if b > a:
                    out.append(Unite(a, b, t.locuteur))
        return sorted(out, key=lambda u: (u.start, u.end))
    raise ValueError(f"mode de découpage inconnu : {mode}")


def couper(u: Unite, probas: Sequence[float] | None, frame_s: float, min_s: float, max_s: float) -> list[Unite]:
    """Coupe récursivement une unité trop longue au minimum de la courbe de parole dans sa partie centrale ; sans courbe,
    au milieu."""
    if u.duree <= max_s:
        return [u]
    a, b = u.start + min_s, u.end - min_s
    t = (u.start + u.end) / 2
    if probas:
        i0, i1 = int(a / frame_s), int(b / frame_s)
        fenetre = list(probas[i0:i1])
        if fenetre:
            j = min(range(len(fenetre)), key=lambda k: fenetre[k])
            t = (i0 + j + 0.5) * frame_s
    t = min(max(t, a), b)
    return (couper(Unite(u.start, t, u.locuteur), probas, frame_s, min_s, max_s)
            + couper(Unite(t, u.end, u.locuteur), probas, frame_s, min_s, max_s))


def fusionner(us: list[Unite], min_s: float, max_s: float, ecart_fusion_s: float) -> list[Unite]:
    out: list[Unite] = []
    for u in sorted(us, key=lambda u: (u.start, u.end)):
        if out:
            p = out[-1]
            court = p.duree < min_s or u.duree < min_s
            if (court and p.locuteur == u.locuteur and u.start - p.end <= ecart_fusion_s
                    and max(p.end, u.end) - p.start <= max_s):
                out[-1] = Unite(p.start, max(p.end, u.end), p.locuteur)
                continue
        out.append(Unite(u.start, u.end, u.locuteur))
    return out


def decouper(mode: str, parole: Sequence | None, tours: Sequence | None, probas: Sequence[float] | None,
             frame_s: float, *, min_s: float = 1.5, max_s: float = 15.0, garde_min_s: float = 0.6,
             ecart_fusion_s: float = 0.8) -> tuple[list[Unite], int]:
    """Rend (tronçons, nombre d'unités écartées car trop courtes)."""
    if not 0 < min_s * 2 <= max_s:
        raise ValueError("il faut 0 < 2 × min_s <= max_s")
    us = [c for u in unites(mode, parole, tours) for c in couper(u, probas, frame_s, min_s, max_s)]
    us = fusionner(us, min_s, max_s, ecart_fusion_s)
    gardees = [Unite(round(u.start, 3), round(u.end, 3), u.locuteur) for u in us if u.duree >= garde_min_s]
    return gardees, len(us) - len(gardees)
