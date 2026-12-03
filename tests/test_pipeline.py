"""Tests d'intégration de l'orchestration, avec un Whisper factice : passe complète, reprise à l'identique sans
retranscription, reprise après arrêt au milieu d'un fichier, re-décision par déplacement des tronçons, révocation d'une
validation humaine, refus d'un changement de réglage lourd. Découpage par énergie et règles seules : aucun modèle."""
import json

import numpy as np
import pytest

from tronconneur import audio, catalogue
from tronconneur.pipeline import Arret, Config, Etat, Pipeline
from tronconneur.sortie import appliquer_decision, lire_manifeste, nom_troncon

SR = 8000
TEXTES = ["il est tombé dans l'escalier", "j'habite 12 rue de la Paix", "elle a 45 ans"]


def _appel(bursts, duree_s):
    """Signal 8 kHz : bruit fort sur les intervalles donnés (parole), bruit très faible ailleurs (silence)."""
    rng = np.random.default_rng(0)
    x = rng.normal(0, 0.0005, int(SR * duree_s)).astype(np.float32)
    for a, b in bursts:
        x[int(a * SR):int(b * SR)] = rng.normal(0, 0.2, int((b - a) * SR)).astype(np.float32)
    return x


class FauxWhisper:
    """Rend les textes dans l'ordre des tronçons (x puis y) ; peut demander l'arrêt après N transcriptions."""

    def __init__(self, textes, etat=None, arret_apres=None):
        self.textes, self.etat, self.arret_apres, self.appels = list(textes), etat, arret_apres, 0

    def identifier(self, x16, langues, **kw):
        return {"langue": "fr", "confiance": 0.99, "masse_retenue": 1.0, "candidate": "fr", "top_brut": [], "probas": {}}

    def transcrire(self, seg, langue):
        texte = self.textes[self.appels]
        self.appels += 1
        if self.arret_apres is not None and self.appels == self.arret_apres:
            self.etat.maj(arreter=True)
        return {"texte": texte, "langue_asr": "fr", "confiance": 0.9, "avg_logprob": -0.2, "no_speech_prob": 0.01,
                "compression_ratio": 1.1, "mots": [], "hallucination": None}


@pytest.fixture
def source(tmp_path):
    s = tmp_path / "source"
    s.mkdir()
    audio.ecrire(s / "a.wav", _appel([(1.0, 3.0), (4.0, 6.0)], 7.0), SR)      # deux tronçons
    audio.ecrire(s / "b.wav", _appel([(1.0, 4.0)], 5.0), SR)                  # un tronçon
    return s


@pytest.fixture
def sans_modeles(monkeypatch):
    monkeypatch.setattr(catalogue, "option_disponible", lambda o: (True, ""))
    monkeypatch.setattr(catalogue, "modele_present", lambda mid: False)      # pas de mesure de parole Silero (P1.4)


def _cfg(source, cible, **kw):
    kw.setdefault("duree_min_s", 0.0)       # les fixtures ont des tronçons courts ; le filtre de durée a son propre test
    return Config(source=str(source), cible=str(cible), lid="lid-whisper-small", asr="asr-whisper-small",
                  vad="vad-energie", identifiants="id-regles", **kw)


def _executer(monkeypatch, cfg, faux, etat=None, **kw):
    monkeypatch.setattr(Pipeline, "_whisper_pour", lambda self, oid: faux)
    return Pipeline(cfg, etat, **kw).executer()


def _ou(cible, nom, ext="wav"):
    """Dossiers (relatifs à la cible) où se trouve l'audio du tronçon : il doit y en avoir exactement un."""
    return sorted(p.parent.relative_to(cible).as_posix() for p in cible.rglob(f"{nom}.{ext}") if ".travail" not in p.parts)


def test_passe_complete_et_reprise_sans_retranscription(tmp_path, source, sans_modeles, monkeypatch):
    cible = tmp_path / "cible"
    faux = FauxWhisper(TEXTES)
    man = _executer(monkeypatch, _cfg(source, cible), faux)
    assert faux.appels == 3
    statuts = {t["nom"]: t["statut"] for t in man["troncons"]}
    assert statuts == {nom_troncon(1, 1): "anonymise", nom_troncon(1, 2): "non_anonymise", nom_troncon(2, 1): "non_anonymise"}
    assert _ou(cible, nom_troncon(1, 1)) == ["fr/anonymise"] and _ou(cible, nom_troncon(2, 1)) == ["fr/non_anonymise"]
    assert (cible / "fr" / "non_anonymise" / f"{nom_troncon(1, 2)}.txt").read_text(encoding="utf-8").strip() == TEXTES[1]
    lourde = json.loads((cible / ".travail" / "config.json").read_text(encoding="utf-8"))
    decision = json.loads((cible / ".travail" / "decision.json").read_text(encoding="utf-8"))
    assert "categories" not in lourde and "cible" not in lourde and lourde["beam_size"] == 5
    assert decision["categories"] == list(Config.__dataclass_fields__["categories"].default_factory()) and "version_decision" in decision
    # relance à l'identique : rien n'est retranscrit (un appel au faux lèverait IndexError sur une liste vide)
    faux2 = FauxWhisper([])
    etat = Etat()
    _executer(monkeypatch, _cfg(source, cible), faux2, etat)
    assert faux2.appels == 0 and any("reprise du travail" in l for l in etat.journal)


def test_redecision_deplace_et_revoque(tmp_path, source, sans_modeles, monkeypatch):
    cible = tmp_path / "cible"
    _executer(monkeypatch, _cfg(source, cible), FauxWhisper(TEXTES))
    appliquer_decision(cible, nom_troncon(1, 1), "valide", "testeur")
    assert _ou(cible, nom_troncon(1, 1)) == ["final/fr"]
    # 1. on ne compte plus l'adresse (âge et date sont obligatoires depuis P1.33) : le tronçon « j'habite 12 rue de la Paix »
    #    devient anonymisé et est DÉPLACÉ (pas réextrait)
    cats = [c for c in Config.__dataclass_fields__["categories"].default_factory() if c != "adresse"]
    etat = Etat()
    man = _executer(monkeypatch, _cfg(source, cible, categories=cats), FauxWhisper([]), etat)
    assert any("recalculées sans retranscrire" in l for l in etat.journal)
    assert {t["nom"]: t["statut"] for t in man["troncons"]}[nom_troncon(1, 2)] == "anonymise"
    assert _ou(cible, nom_troncon(1, 2)) == ["fr/anonymise"]
    assert _ou(cible, nom_troncon(1, 2), "txt") == ["fr/anonymise"]
    assert [t for t in man["troncons"] if t["nom"] == nom_troncon(1, 1)][0]["validation"] == "valide"
    assert len(list((cible / ".travail").glob("identifiants.*"))) == 1                 # anciens verdicts mis de côté
    # 2. seuil de confiance au-dessus de la confiance du faux : tout devient non anonymisé, la validation est révoquée
    man = _executer(monkeypatch, _cfg(source, cible, categories=cats, seuil_confiance=0.95), FauxWhisper([]))
    t11 = [t for t in man["troncons"] if t["nom"] == nom_troncon(1, 1)][0]
    assert t11["statut"] == "non_anonymise" and t11["validation"] is None and t11["valide_le"] is None
    assert _ou(cible, nom_troncon(1, 1)) == ["fr/non_anonymise"] and not list((cible / "final").rglob("*.wav"))
    lignes = [json.loads(l) for l in (cible / "validation.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [l["decision"] for l in lignes] == ["valide", "revoque"]
    assert lignes[1]["auteur"] == "outil" and lignes[1]["ancienne"] == "valide" and "confiance_asr_basse" in lignes[1]["motifs"]
    assert nom_troncon(1, 1) not in (cible / "final" / "README.md").read_text(encoding="utf-8")
    # 3. `redecision=True` force le recalcul même à réglages identiques
    etat = Etat()
    _executer(monkeypatch, _cfg(source, cible, categories=cats, seuil_confiance=0.95), FauxWhisper([]), etat, redecision=True)
    assert any("tri rejoué" in l for l in etat.journal)
    assert len(list((cible / ".travail").glob("identifiants.*"))) == 3


def test_changement_de_reglage_lourd_refuse(tmp_path, source, sans_modeles, monkeypatch):
    cible = tmp_path / "cible"
    _executer(monkeypatch, _cfg(source, cible), FauxWhisper(TEXTES))
    with pytest.raises(ValueError, match="beam_size"):
        _executer(monkeypatch, _cfg(source, cible, beam_size=1), FauxWhisper([]))
    with pytest.raises(ValueError, match="source"):
        autre = tmp_path / "autre"
        autre.mkdir()
        audio.ecrire(autre / "c.wav", _appel([(1.0, 3.0)], 4.0), SR)
        _executer(monkeypatch, _cfg(autre, cible), FauxWhisper([]))


def test_reprise_apres_arret_au_milieu_d_un_fichier(tmp_path, source, sans_modeles, monkeypatch):
    cible = tmp_path / "cible"
    etat = Etat()
    faux = FauxWhisper(TEXTES, etat, arret_apres=1)
    with pytest.raises(Arret):
        _executer(monkeypatch, _cfg(source, cible), faux, etat)
    assert etat.statut == "arrete" and faux.appels == 1
    partiel = cible / ".travail" / "asr" / "1.partiel.json"
    assert len(json.loads(partiel.read_text(encoding="utf-8"))) == 1 and not (cible / ".travail" / "asr" / "1.json").exists()
    faux2 = FauxWhisper(TEXTES[1:])
    etat2 = Etat()
    man = _executer(monkeypatch, _cfg(source, cible), faux2, etat2)
    assert faux2.appels == 2 and any("reprise au tronçon 2/2" in l for l in etat2.journal)
    assert not partiel.exists() and len(json.loads((cible / ".travail" / "asr" / "1.json").read_text(encoding="utf-8"))) == 2
    assert [t["texte"] for t in man["troncons"]] == TEXTES


def test_config_depuis_manifeste(tmp_path, source, sans_modeles, monkeypatch):
    cible = tmp_path / "cible"
    cfg = _cfg(source, cible, beam_size=1, seuil_confiance=0.7)
    _executer(monkeypatch, cfg, FauxWhisper(TEXTES))
    relue = Config.depuis_manifeste(cible)
    assert relue.empreinte_lourde() == cfg.empreinte_lourde() and relue.seuil_confiance == 0.7
    assert lire_manifeste(cible)["config"]["beam_size"] == 1


def test_config_depuis_manifeste_suit_le_dossier_donne(tmp_path, source, sans_modeles, monkeypatch):
    """Une cible copiée ne doit pas renvoyer vers l'original (la re-décision d'une copie réécrivait l'original)."""
    import shutil
    cible = tmp_path / "cible"
    _executer(monkeypatch, _cfg(source, cible, beam_size=1), FauxWhisper(TEXTES))
    copie = tmp_path / "copie"
    shutil.copytree(cible, copie)
    assert Config.depuis_manifeste(copie).cible == str(copie.resolve())


@pytest.mark.parametrize("champ,valeur", [("seuil_confiance", float("nan")), ("seuil_confiance", 1.5), ("seuil_confiance", "0.5"),
                                          ("beam_size", 0), ("beam_size", 2.5), ("min_s", 10.0), ("categories", ["inconnue"]),
                                          ("categories", "personne")])
def test_config_refuse_les_valeurs_invalides(tmp_path, source, sans_modeles, champ, valeur):
    cfg = _cfg(source, tmp_path / "cible")
    setattr(cfg, champ, valeur)
    with pytest.raises(ValueError):
        cfg.verifier()


def test_redecider_signale_ou_fusionne_les_categories_masquees(tmp_path, source, sans_modeles, monkeypatch, capsys):
    """AA : un manifeste sans « maladie » (décision 4 non propagée) ne la fait pas disparaître en silence de `redecider`."""
    from tronconneur import cli
    from tronconneur.identifiants import DEFAUT
    assert cli.categories_masquees(DEFAUT) == [] and cli.categories_masquees(["personne"])[0] == "adresse"
    cible = tmp_path / "cible"
    ancien = [c for c in DEFAUT if c != "maladie"]
    _executer(monkeypatch, _cfg(source, cible, beam_size=1, categories=ancien), FauxWhisper(TEXTES))
    vu = []
    monkeypatch.setattr(cli, "_executer", lambda cfg, threads, redecision=False: vu.append(list(cfg.categories)) or 0)
    assert cli.main(["redecider", str(cible)]) == 0
    assert "maladie" in capsys.readouterr().err and "maladie" not in vu[-1]
    assert cli.main(["redecider", str(cible), "--defaut"]) == 0
    assert "maladie" not in capsys.readouterr().err and vu[-1] == ancien + ["maladie"]
    assert cli.main(["redecider", str(cible), "--categories", "personne,maladie"]) == 0
    assert vu[-1] == ["personne", "maladie"]


def test_repechage_survit_a_la_redecision(tmp_path, source, sans_modeles, monkeypatch):
    """P1.33 : un tronçon repêché (double écoute) reste dans final/ quand le tri est rejoué, tant que sa classe d'écart
    est repêchable ; il retombe dans non_anonymise/ si le tri en fait un tronçon à règle ou à entités multiples."""
    from tronconneur.sortie import appliquer_repechage
    cible = tmp_path / "cible"
    # confiance exigée au-dessus de celle du faux : tout est écarté, classe A (motif ASR seul, aucune entité)
    man = _executer(monkeypatch, _cfg(source, cible, seuil_confiance=0.95), FauxWhisper(TEXTES))
    t11 = [t for t in man["troncons"] if t["nom"] == nom_troncon(1, 1)][0]
    assert t11["statut"] == "non_anonymise" and t11["classe_ecart"] == "A"
    appliquer_repechage(cible, nom_troncon(1, 1), "sans_identifiant", "Rawi")
    t = appliquer_repechage(cible, nom_troncon(1, 1), "sans_identifiant", "Guillaume")
    assert t["repeche"] and _ou(cible, nom_troncon(1, 1)) == ["final/fr"]
    man = _executer(monkeypatch, _cfg(source, cible, seuil_confiance=0.95), FauxWhisper([]), redecision=True)
    t11 = [t for t in man["troncons"] if t["nom"] == nom_troncon(1, 1)][0]
    assert t11["repeche"] and t11["validation"] == "valide" and len(t11["repechage"]) == 2
    assert _ou(cible, nom_troncon(1, 1)) == ["final/fr"]


def test_redecider_duree_min(tmp_path, source, sans_modeles, monkeypatch):
    """P1.42 : `redecider --duree-min 0` garde les tronçons courts ; sans l'option, la valeur du manifeste est conservée."""
    from tronconneur import cli
    cible = tmp_path / "cible"
    _executer(monkeypatch, _cfg(source, cible, beam_size=1, duree_min_s=1.5), FauxWhisper(TEXTES))
    vu = []
    monkeypatch.setattr(cli, "_executer", lambda cfg, threads, redecision=False: vu.append(cfg.duree_min_s) or 0)
    assert cli.main(["redecider", str(cible)]) == 0 and vu[-1] == 1.5
    assert cli.main(["redecider", str(cible), "--duree-min", "0"]) == 0 and vu[-1] == 0.0
