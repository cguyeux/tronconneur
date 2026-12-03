"""Filtre « sans parole » (décision 5, P1.4) : Whisper invente « Thank you » sur un tronçon sans parole, que seule la
probabilité de parole maximale de Silero trahit. Décision pure, puis pipeline avec un Silero factice."""
import json

from test_pipeline import FauxWhisper, _cfg, _executer, source, sans_modeles  # noqa: F401

from tronconneur import catalogue, pipeline
from tronconneur.identifiants import SEUIL_PAROLE, VERSION_DECISION, decider


TEXTES = ["il est tombé dans l'escalier", "thank you", "la porte est ouverte"]      # aucun identifiant pour les règles


def _asr():
    return {"texte": "thank you", "confiance": 0.9, "hallucination": None}


def test_decision_sans_parole_ecartee():
    v = decider(_asr(), [], parole_max=0.10)
    assert v.statut == "non_anonymise" and v.motifs == ["transcription:sans_parole"]


def test_decision_parole_presente_ou_non_mesuree_garde():
    assert decider(_asr(), [], parole_max=0.9).statut == "anonymise"
    assert decider(_asr(), [], parole_max=None).statut == "anonymise"          # mesure absente : le filtre n'agit pas
    assert decider(_asr(), [], parole_max=SEUIL_PAROLE).statut == "anonymise"  # le seuil lui-même est de la parole
    assert decider(_asr(), [], parole_max=0.347).statut == "non_anonymise"     # 14_17 (911), « Thank you » sans parole
    assert decider(_asr(), [], parole_max=0.45).statut == "anonymise"          # 7_5 (911), vraie parole


def test_filtre_coupe_par_un_seuil_nul():
    assert decider(_asr(), [], parole_max=0.0, seuil_parole=0.0).statut == "anonymise"


def test_version_de_decision():
    assert VERSION_DECISION >= 5


class FauxSilero:
    """Un maximum par tronçon, dans l'ordre : a.wav (2 tronçons) puis b.wav (1)."""
    valeurs = [0.9, 0.1, 0.9]
    appels = 0

    def __init__(self, *a, **kw):
        pass

    def probas(self, x16):
        v = FauxSilero.valeurs[FauxSilero.appels]
        FauxSilero.appels += 1
        return [0.0, v, 0.0]


def test_pipeline_ecarte_le_troncon_sans_parole_et_met_la_mesure_en_cache(tmp_path, source, sans_modeles, monkeypatch):
    FauxSilero.appels = 0
    monkeypatch.setattr(catalogue, "modele_present", lambda mid: True)
    monkeypatch.setattr(pipeline, "SileroVAD", FauxSilero)
    cible = tmp_path / "cible"
    man = _executer(monkeypatch, _cfg(source, cible), FauxWhisper(TEXTES))
    st = [(t["nom"], t["statut"], t["parole_max"], t["motifs"]) for t in man["troncons"]]
    assert [s[1] for s in st] == ["anonymise", "non_anonymise", "anonymise"], st
    assert st[1][2] == 0.1 and st[1][3] == ["transcription:sans_parole"]
    assert FauxSilero.appels == 3
    caches = sorted((cible / ".travail" / "parole").glob("*.json"))
    assert [json.loads(c.read_text()) for c in caches] == [[0.9, 0.1], [0.9]]
    # re-décision à seuil nul : plus de filtre, aucune mesure relancée ; remise au seuil par défaut : cache relu, aucune mesure non plus
    man = _executer(monkeypatch, _cfg(source, cible, seuil_parole=0.0), FauxWhisper([]))
    assert [t["statut"] for t in man["troncons"]] == ["anonymise"] * 3
    man = _executer(monkeypatch, _cfg(source, cible), FauxWhisper([]))
    assert [t["statut"] for t in man["troncons"]] == ["anonymise", "non_anonymise", "anonymise"]
    assert FauxSilero.appels == 3


def test_pipeline_sans_modele_silero_ne_filtre_pas_et_le_dit(tmp_path, source, sans_modeles, monkeypatch):
    from tronconneur.pipeline import Etat
    etat = Etat()
    man = _executer(monkeypatch, _cfg(source, tmp_path / "cible"), FauxWhisper(TEXTES), etat)
    assert all(t["statut"] == "anonymise" and t["parole_max"] is None for t in man["troncons"])
    assert any("sans parole ne sont pas filtrés" in m for m in etat.instantane()["journal"]), etat.instantane().keys()


def test_decision_troncon_trop_court_ecarte():
    v = decider(_asr(), [], duree_s=2.4)
    assert v.statut == "non_anonymise" and v.motifs == ["troncon_trop_court"]
    assert decider(_asr(), [], duree_s=3.0).statut == "anonymise"                         # le seuil lui-même est retenu
    assert decider(_asr(), [], duree_s=None).statut == "anonymise"                        # durée inconnue : pas de filtre
    assert decider(_asr(), [], duree_s=0.5, duree_min_s=0.0).statut == "anonymise"        # filtre coupé
    assert VERSION_DECISION >= 7
