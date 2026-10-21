"""Tests de la logique pure : découpage, règles, décision, langue, hallucinations, nommage."""
import unicodedata

import pytest

from tronconneur import regles
from tronconneur.decoupage import Unite, couper, decouper, fusionner
from tronconneur.diarisation import Tour
from tronconneur.identifiants import decider
from tronconneur.sortie import nom_troncon
from tronconneur.vad import Segment, probs_to_segments
from tronconneur.whisper import decider_langue, motif_hallucination


# ---------- découpage ----------
def test_vad_simple_garde_les_phrases():
    parole = [Segment(0.0, 3.0), Segment(4.0, 9.0)]
    tr, ec = decouper("vad", parole, None, None, 0.032)
    assert [(t.start, t.end) for t in tr] == [(0.0, 3.0), (4.0, 9.0)] and ec == 0


def test_unite_longue_coupee_au_creux():
    probas = [1.0] * 1000
    probas[500] = 0.0                                          # creux à 16 s
    u = couper(Unite(0.0, 32.0), probas, 0.032, 1.5, 15.0)
    assert all(x.duree <= 15.0 for x in u)
    assert any(abs(x.end - 16.0) < 0.1 for x in u)


def test_unite_longue_sans_courbe_coupee_au_milieu():
    u = couper(Unite(0.0, 20.0), None, 0.032, 1.5, 15.0)
    assert [(x.start, x.end) for x in u] == [(0.0, 10.0), (10.0, 20.0)]


def test_fusion_des_fragments_courts_meme_locuteur():
    us = [Unite(0.0, 0.8, 1), Unite(1.0, 2.0, 1), Unite(2.3, 3.0, 0)]
    out = fusionner(us, 1.5, 15.0, 0.8)
    assert [(u.start, u.end, u.locuteur) for u in out] == [(0.0, 2.0, 1), (2.3, 3.0, 0)]


def test_fusion_ne_depasse_pas_max():
    us = [Unite(0.0, 14.5), Unite(14.8, 15.5)]
    assert len(fusionner(us, 1.5, 15.0, 0.8)) == 2


def test_fragments_trop_courts_ecartes():
    tr, ec = decouper("vad", [Segment(0.0, 0.3), Segment(5.0, 8.0)], None, None, 0.032)
    assert len(tr) == 1 and ec == 1


def test_les_deux_intersecte_tours_et_parole():
    tours = [Tour(0.0, 5.0, 0), Tour(5.0, 10.0, 1)]
    parole = [Segment(1.0, 4.0), Segment(6.0, 9.5)]
    tr, _ = decouper("les_deux", parole, tours, None, 0.032)
    assert [(t.start, t.end, t.locuteur) for t in tr] == [(1.0, 4.0, 0), (6.0, 9.5, 1)]


def test_mode_inconnu():
    with pytest.raises(ValueError):
        decouper("autre", [], [], None, 0.032)


def test_hysterese_vad():
    probs = [0.0] * 10 + [0.9] * 30 + [0.0] * 30
    segs = probs_to_segments(probs, 0.032, threshold=0.5, min_silence_s=0.1, pad_s=0.0)
    assert len(segs) == 1 and abs(segs[0].start - 0.32) < 1e-6


# ---------- règles ----------
@pytest.mark.parametrize("texte,cat", [
    ("mon numéro c'est zéro six douze trente-quatre cinquante-six", "telephone"),
    ("call me at 555 123 4567", "telephone"),
    ("j'habite 12 bis rue de la Paix", "adresse"),
    ("it's on 42 Elm Street", "adresse"),
    ("Hauptstraße 5 bitte", "adresse"),
    ("il a quatre-vingt-deux ans", "age"),
    ("he is 45 years old", "age"),
    ("plaque AB-123-CD", "plaque"),
    ("jean.dupont@gmail.com", "courriel"),
    ("né le 3 mai", "date"),
])
def test_regles_detectent(texte, cat):
    assert cat in {d.categorie for d in regles.detecter(texte)}


@pytest.mark.parametrize("texte", [
    "on est sur place avec les pompiers", "au cours de la nuit il est tombé", "I need an ambulance on the way",
    "à la place de lui", "il respire mal, venez vite", "en route vers l'hôpital",
])
def test_regles_ne_sur_detectent_pas_le_courant(texte):
    assert regles.detecter(texte) == []


def test_regles_filtrent_par_categorie():
    assert regles.detecter("il a 45 ans", {"telephone"}) == []


# ---------- décision ----------
def _asr(conf=0.9, hallu=None, texte="il est tombé"):
    return {"texte": texte, "confiance": conf, "hallucination": hallu}


def test_decision_anonymise():
    v = decider(_asr(), [])
    assert v.statut == "anonymise" and v.motifs == []


def test_decision_entite():
    d = regles.Detection("personne", 0, 4, "Jean", "gliner", 0.9, "person")
    v = decider(_asr(), [d])
    assert v.statut == "non_anonymise" and v.motifs == ["entite:personne"]


def test_decision_confiance_basse_et_hallucination():
    v = decider(_asr(conf=0.2, hallu="vide", texte=""), [])
    assert v.statut == "non_anonymise"
    assert "confiance_asr_basse" in v.motifs and "transcription:vide" in v.motifs


# ---------- langue ----------
def test_langue_restreinte_et_renormalisee():
    r = decider_langue({"fr": 0.6, "en": 0.2, "ja": 0.2}, ["fr", "en"])
    assert r["langue"] == "fr" and abs(r["confiance"] - 0.75) < 1e-6 and abs(r["masse_retenue"] - 0.8) < 1e-6


def test_langue_hors_liste_va_en_autre():
    r = decider_langue({"ja": 0.9, "fr": 0.05, "en": 0.05}, ["fr", "en"])
    assert r["langue"] == "autre" and r["candidate"] in ("fr", "en")


def test_langue_indecise_va_en_autre():
    r = decider_langue({"fr": 0.4, "it": 0.4, "en": 0.2}, ["fr", "it", "en"])
    assert r["langue"] == "autre"


# ---------- hallucinations ----------
@pytest.mark.parametrize("r,motif", [
    ({"texte": " ", "compression_ratio": 1.0}, "vide"),
    ({"texte": "la la la la la la la la", "compression_ratio": 3.1}, "repetition"),
    ({"texte": "Sous-titres réalisés par la communauté d'Amara.org", "compression_ratio": 1.2}, "formule_de_sous_titrage"),
    ({"texte": "Thank you for watching!", "compression_ratio": 1.0}, "formule_de_sous_titrage"),
    ({"texte": "oui", "no_speech_prob": 0.9, "avg_logprob": -1.5}, "silence_probable"),
    ({"texte": "il est tombé dans l'escalier", "compression_ratio": 1.1}, None),
])
def test_hallucinations(r, motif):
    assert motif_hallucination(r) == motif


# ---------- nommage ----------
def test_nom_troncon_nfc():
    n = nom_troncon(3, 12)
    assert n == "tronçon_3_12" and unicodedata.is_normalized("NFC", n)


# ---------- complétude des modèles ----------
def test_modele_incomplet_non_present(tmp_path, monkeypatch):
    import json
    from tronconneur import catalogue
    monkeypatch.setenv("TRONCONNEUR_MODELES", str(tmp_path))
    d = tmp_path / "silero-vad-v6"
    d.mkdir()
    (d / ".complet").write_text(json.dumps({"sha256": {"silero_vad.onnx": "x"}, "taille_octets": 4}))
    assert not catalogue.modele_present("silero-vad-v6")              # poids absents (copie interrompue)
    (d / "silero_vad.onnx").write_bytes(b"ab")
    assert not catalogue.modele_present("silero-vad-v6")              # taille fausse
    (d / "silero_vad.onnx").write_bytes(b"abcd")
    assert catalogue.modele_present("silero-vad-v6")


@pytest.mark.parametrize("texte,attendu", [
    ("I", False), ("you", False), ("your mother", False), ("Sir", False), ("ma'am", False), ("madame", False),
    ("quelqu'un", False), ("Larry", True), ("Alex Doner", True), ("Jean Dupont", True), ("my son Kevin", True),
])
def test_entite_personne_nominative(texte, attendu):
    from tronconneur.identifiants import nominatif
    assert nominatif(texte) is attendu


def test_ordre_des_etiquettes_gliner_independant_du_hachage():
    """P1.13 : l'ordre des étiquettes du prompt GLiNER ne doit pas suivre le hachage des chaînes (PYTHONHASHSEED),
    sinon deux processus rendent des scores différents sur un même texte."""
    import os
    import subprocess
    import sys
    code = ("from tronconneur.identifiants import DEFAUT, etiquettes_gliner; print(list(etiquettes_gliner(set(DEFAUT))))")
    sorties = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                              env={**os.environ, "PYTHONHASHSEED": str(s)}).stdout for s in (1, 2, 3, 4, 5)}
    assert len(sorties) == 1


def test_seuil_gliner_par_categorie():
    """P1.4 : un empan « date » à 0,2 est retenu (seuil 0,15), un empan « personne » au même score ne l'est pas (seuil 0,3)."""
    from tronconneur.gliner_onnx import Empan
    from tronconneur.identifiants import DEFAUT, Detecteur, SEUILS_GLINER_CATEGORIE, etiquettes_gliner

    class FauxGliner:
        def predire(self, texte, etiquettes, seuil):
            assert seuil == 0.15                                  # inférence au plus bas seuil, filtrage ensuite
            return [Empan(0, 4, "date of birth", 0.2, "1990"), Empan(5, 9, "person", 0.2, "Jean Dupont")]

    d = object.__new__(Detecteur)
    d.categories, d.regles, d.xlmr, d.gliner = set(DEFAUT), False, None, FauxGliner()
    d.seuil_gliner, d.seuils_categorie = 0.3, SEUILS_GLINER_CATEGORIE
    d.labels = etiquettes_gliner(d.categories)
    assert [x.categorie for x in d.detecter("1990 Jean Dupont")] == ["date"]
    assert "maladie" in DEFAUT


# ---------- profils de machine ----------
def test_profils_references_valides():
    from tronconneur import catalogue
    assert list(catalogue.PROFILS_PAR_ID) == ["base", "cpu", "gpu", "gpu_haut"]
    for p in catalogue.PROFILS:
        assert p.mode in catalogue.MODES and 1 <= p.beam_size <= 10
        for etape, oid in p.options.items():
            o = catalogue.OPTIONS_PAR_ID[oid]
            assert o.etape == etape and p.mode in o.modes, (p.id, etape, oid)
    # le tri des identifiants ne dépend pas de la machine
    assert len({p.options["identifiants"] for p in catalogue.PROFILS}) == 1


def test_profils_du_plus_leger_au_plus_fort():
    from tronconneur import catalogue
    taille = {m.id: m.taille_mo for m in catalogue.MODELES.values()}
    poids = [taille[catalogue.OPTIONS_PAR_ID[p.options["asr"]].modeles[0]] for p in catalogue.PROFILS]
    assert poids == sorted(poids)


@pytest.mark.parametrize("m, gpu, attendu", [
    ({"coeurs": 4, "ram_go": 8, "vram_go": None}, False, "base"),
    ({"coeurs": 16, "ram_go": 64, "vram_go": None}, False, "cpu"),
    ({"coeurs": 16, "ram_go": 8, "vram_go": None}, False, "base"),
    ({"coeurs": 8, "ram_go": 32, "vram_go": 8}, True, "gpu"),
    ({"coeurs": 64, "ram_go": 125, "vram_go": 40}, True, "gpu_haut"),
    ({"coeurs": 64, "ram_go": 125, "vram_go": 40}, False, "cpu"),         # carte vue mais CUDA inutilisable
])
def test_profil_conseille(monkeypatch, m, gpu, attendu):
    from tronconneur import catalogue
    monkeypatch.setattr(catalogue, "option_disponible", lambda o: (True, ""))
    monkeypatch.setattr(catalogue, "gpu_disponible", lambda: (gpu, ""))
    assert catalogue.profil_conseille(m) == attendu


def test_profil_indisponible_si_modele_absent(monkeypatch):
    from tronconneur import catalogue
    monkeypatch.setattr(catalogue, "modele_present", lambda mid: mid != "whisper-small-int8")
    ok, motif = catalogue.profil_disponible(catalogue.PROFILS_PAR_ID["base"])
    assert not ok and "whisper-small-int8" in motif
