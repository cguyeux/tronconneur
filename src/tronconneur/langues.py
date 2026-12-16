"""Langues proposées au classifieur, codes ISO 639-1 tels que Whisper les emploie."""
from __future__ import annotations

from .textes import Texte

LANGUES = {
    "fr": "français", "en": "anglais", "de": "allemand", "es": "espagnol",
    "pl": "polonais", "ru": "russe", "it": "italien", "ar": "arabe", "pt": "portugais",
}
# Les sept langues demandées le 2026-10-14, plus l'espagnol, classé « difficile à éviter » par la visio du même jour,
# et le portugais ajouté le 2026-12-03 (partenaires de Bragance, décision de CG)
DEFAUT = ["fr", "en", "de", "es", "pl", "ru", "it", "ar", "pt"]
AUTRE = "autre"


def libelle(code: str) -> str:
    return LANGUES.get(code, "autre langue ou incertain" if code == AUTRE else code)


def valider(codes: list[str]) -> list[str]:
    inconnus = [c for c in codes if c not in LANGUES]
    if inconnus:
        raise ValueError(Texte("srv.langues.inconnues", "langues inconnues : {inconnus} (connues : {connues})",
                               inconnus=str(inconnus), connues=str(sorted(LANGUES))))
    if not codes:
        raise ValueError(Texte("srv.langues.aucune", "au moins une langue doit être retenue"))
    return list(dict.fromkeys(codes))
