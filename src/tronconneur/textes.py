"""Textes du serveur affichés par l'interface, qui les traduit à l'affichage (`web/i18n/<langue>.json`).

Un `Texte` EST la chaîne française : journaux, fichiers, ligne de commande et exceptions la reçoivent telle quelle. Il
retient en plus sa clé et ses paramètres, que `structure()` met en JSON pour la page. Le modèle français doit être
identique à l'entrée de même clé dans `fr.json` (`tests/test_i18n.py`) ; seuls des champs simples `{nom}` sont permis,
sans format ni conversion : la page ne sait pas les appliquer.
"""
from __future__ import annotations


class Texte(str):
    cle: str
    params: dict

    def __new__(cls, cle: str, modele: str, /, **params):
        t = super().__new__(cls, modele.format(**params))
        t.cle, t.params = cle, params
        return t

    def __reduce__(self):                      # copie ou sérialisation Python : la chaîne seule
        return str, (str(self),)


def joint(*parties: str) -> Texte:
    """Concaténation de textes, traduits chacun de leur côté (les chaînes ordinaires restent telles quelles)."""
    t = str.__new__(Texte, "".join(parties))
    t.cle, t.params = "_joint", {"parties": list(parties)}
    return t


def structure(v):
    """Forme JSON d'un texte ou d'un paramètre : {cle, params} pour un `Texte`, {liste, sep} pour une liste."""
    if isinstance(v, Texte):
        if v.cle == "_joint":
            return {"cle": v.cle, "params": {"parties": {"liste": [structure(x) for x in v.params["parties"]], "sep": ""}}}
        return {"cle": v.cle, "params": {k: structure(x) for k, x in v.params.items()}}
    if isinstance(v, (list, tuple)):
        return {"liste": [structure(x) for x in v], "sep": ", "}
    return v if isinstance(v, (int, float)) else str(v)


def de_exception(e: BaseException) -> dict | None:
    """Structure du message d'une exception levée avec un `Texte` ; `None` pour un message du système ou d'une
    bibliothèque, qui s'affiche tel quel."""
    a = e.args[0] if len(e.args) == 1 else None
    return structure(a) if isinstance(a, Texte) else None
