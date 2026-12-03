"""P1.38 : liste de termes à bannir propre au site. Comparaison tolérante aux déformations de l'ASR, refus des termes trop
courts, écart en classe C (jamais repêchable), empreinte de décision sans fuite du contenu, rejeu quand la liste change."""
import json

import pytest

from tronconneur.identifiants import classe_ecart
from tronconneur.pipeline import Config, Etat
from tronconneur.sortie import nom_troncon
from tronconneur.termes import Termes, distance, normaliser, tolerance

from test_pipeline import TEXTES, FauxWhisper, _cfg, _executer, _ou, source, sans_modeles  # noqa: F401  (fixtures)


def _trouve(termes, texte):
    return [d.texte for d in Termes(termes).detecter(texte)]


def test_normalisation_ignore_accents_casse_et_ponctuation():
    assert normaliser("Saint-Génis  Pouilly") == "saint genis pouilly"
    assert normaliser("BÂTIMENT 40") == "batiment 40"


@pytest.mark.parametrize("n,attendu", [(3, 0), (4, 0), (5, 1), (8, 1), (11, 1), (12, 2), (17, 2)])
def test_tolerance_selon_la_longueur(n, attendu):
    assert tolerance(n) == attendu


@pytest.mark.parametrize("a,b,limite,attendu", [("meyrin", "meyrin", 1, 0), ("meyrin", "meirin", 1, 1),
                                                ("meyrin", "meyirn", 1, 1), ("meyrin", "mayrain", 1, 2),
                                                ("abcdefgh", "abc", 2, 3)])
def test_distance_dedition_avec_transposition(a, b, limite, attendu):
    assert distance(a, b, limite) == attendu


@pytest.mark.parametrize("termes,texte,attendu", [
    (["Meyrin"], "on est à meyrin en ce moment", ["meyrin"]),                          # casse
    (["Meyrin"], "on est à Meirin en ce moment", ["Meirin"]),                          # faute de l'ASR (une édition)
    (["Meyrin"], "on est à Meyrinn en ce moment", ["Meyrinn"]),
    (["Saint-Genis-Pouilly"], "je suis à saint genis pouilly", ["saint genis pouilly"]),   # tirets contre espaces
    (["Saint-Genis-Pouilly"], "je suis à Saintgenis Pouilly", ["Saintgenis Pouilly"]),     # mots recollés
    (["Saint Genis"], "je suis à Saint-Genis", ["Saint-Genis"]),
    (["bâtiment 40"], "au batiment 40 il y a de la fumée", ["batiment 40"]),           # accents
    (["Vincent Dupont"], "ici Vincent Dupond", ["Vincent Dupond"]),
    (["CERN"], "du CERN à l'entrée", ["CERN"]),
])
def test_terme_trouve_meme_deforme(termes, texte, attendu):
    assert _trouve(termes, texte) == attendu


@pytest.mark.parametrize("termes,texte", [
    (["Versonnex"], "il n'y a personne ici"),                       # deux éditions à 9 lettres : hors tolérance
    (["Meyrin"], "on est à Marin en ce moment"),                    # deux éditions : hors tolérance à 6 lettres
    (["CERN"], "du cerf à l'entrée"),                               # un terme de 4 lettres se compare à l'exact
    (["CERN"], "c'est certain"),
    (["Saint-Genis"], "saint-etienne"),
    (["bâtiment 40"], "au bâtiment 41 il y a de la fumée"),
    (["Vincent Dupont"], "ici Vincent Martin"),
    (["escalier"], "il est tombé dans la cuisine"),
])
def test_mot_voisin_ou_different_ne_declenche_pas(termes, texte):
    assert _trouve(termes, texte) == []


def test_nom_a_une_lettre_pres_est_detecte_par_prudence():
    """Saint-Denis ne se distingue pas d'une transcription fautive de Saint-Genis : dans le doute, détecter (coût : un
    tronçon écarté de plus). Limite assumée de la comparaison tolérante, à mesurer sur le corpus du site (P1.38)."""
    assert _trouve(["Saint-Genis"], "saint-denis") == ["saint-denis"]


def test_deux_termes_voisins_donnent_deux_detections_et_une_variante_une_seule():
    t = Termes(["Meyrin", "Saint-Genis"])
    assert [d.texte for d in t.detecter("de Meyrin à Saint Genis")] == ["Meyrin", "Saint Genis"]
    doublons = Termes(["Saint-Genis", "Saint Genis", "saint génis"])
    assert len(doublons) == 1 and len(doublons.detecter("à Saint-Genis")) == 1


def test_empans_rendus_sur_le_texte_d_origine():
    d = Termes(["Dupont"]).detecter("Monsieur  DUPONT, bonjour")[0]
    assert "Monsieur  DUPONT, bonjour"[d.start:d.end] == "DUPONT" and d.categorie == "terme" and d.source == "termes"


def test_fichier_commentaires_lignes_vides_et_erreurs(tmp_path):
    f = tmp_path / "termes.txt"
    f.write_text("﻿# bâtiments\nBâtiment 40  # le hall\n\n  Meyrin\n", encoding="utf-8")
    t = Termes.lire(f)
    assert [x.brut for x in t.termes] == ["Bâtiment 40", "Meyrin"]
    f.write_text("Meyrin\nde\n", encoding="utf-8")
    with pytest.raises(ValueError, match="ligne 2"):
        Termes.lire(f)
    with pytest.raises(ValueError, match="illisible"):
        Termes.lire(tmp_path / "absent.txt")
    f.write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(ValueError, match="illisible"):
        Termes.lire(f)


def test_empreinte_stable_et_sensible_au_contenu_seulement():
    assert Termes(["Meyrin", "Dupont"]).empreinte == Termes(["dupont", "MEYRIN", "Meyrin"]).empreinte
    assert Termes(["Meyrin"]).empreinte != Termes(["Meyrin", "Dupont"]).empreinte


def test_terme_du_site_ecarte_en_classe_c_jamais_repechable():
    det = Termes(["Dupont"]).detecter("ici Dupont")
    ent = [{"source": e.source, "categorie": e.categorie} for e in det]
    assert classe_ecart(["entite:terme"], ent) == "C"


def test_pipeline_ecarte_le_troncon_et_ne_ficher_pas_le_contenu(tmp_path, source, sans_modeles, monkeypatch):  # noqa: F811
    liste = tmp_path / "termes.txt"
    liste.write_text("escalier\n", encoding="utf-8")
    cible = tmp_path / "cible"
    man = _executer(monkeypatch, _cfg(source, cible, fichier_termes=str(liste)), FauxWhisper(TEXTES))
    t11 = [t for t in man["troncons"] if t["nom"] == nom_troncon(1, 1)][0]
    assert t11["statut"] == "non_anonymise" and "entite:terme" in t11["motifs"] and t11["classe_ecart"] == "C"
    assert _ou(cible, nom_troncon(1, 1)) == ["fr/non_anonymise"]
    decision = json.loads((cible / ".travail" / "decision.json").read_text(encoding="utf-8"))
    assert decision["termes"] == Termes.lire(liste).empreinte
    for p in (cible / ".travail").glob("*.json"):                      # le contenu de la liste ne figure dans aucune empreinte
        assert "escalier" not in p.read_text(encoding="utf-8").replace("tombé dans l'escalier", "")
    assert "fichier_termes" not in json.loads((cible / ".travail" / "config.json").read_text(encoding="utf-8"))


def test_changer_la_liste_rejoue_le_tri_sans_retranscrire(tmp_path, source, sans_modeles, monkeypatch):  # noqa: F811
    liste = tmp_path / "termes.txt"
    liste.write_text("escalier\n", encoding="utf-8")
    cible = tmp_path / "cible"
    _executer(monkeypatch, _cfg(source, cible, fichier_termes=str(liste)), FauxWhisper(TEXTES))
    liste.write_text("cuisine\n", encoding="utf-8")                     # même chemin, autre contenu
    etat, faux = Etat(), FauxWhisper([])
    man = _executer(monkeypatch, _cfg(source, cible, fichier_termes=str(liste)), faux, etat)
    assert faux.appels == 0 and any("termes" in l and "recalculées" in l for l in etat.journal)
    assert {t["nom"]: t["statut"] for t in man["troncons"]}[nom_troncon(1, 1)] == "anonymise"
    # retirer la liste rejoue aussi le tri
    etat = Etat()
    _executer(monkeypatch, _cfg(source, cible), FauxWhisper([]), etat)
    assert any("recalculées" in l for l in etat.journal)


def test_cible_sans_liste_garde_l_empreinte_d_avant(tmp_path, source, sans_modeles, monkeypatch):  # noqa: F811
    """Sans liste, l'empreinte de décision n'a pas de clé `termes` : une cible traitée avant P1.38 n'est pas rejouée."""
    assert "termes" not in Config(source=str(source), cible=str(tmp_path / "c")).empreinte_decision()
    cible = tmp_path / "cible"
    _executer(monkeypatch, _cfg(source, cible), FauxWhisper(TEXTES))
    etat = Etat()
    _executer(monkeypatch, _cfg(source, cible), FauxWhisper([]), etat)
    assert any("reprise du travail" in l for l in etat.journal)


def test_liste_absente_ou_invalide_refusee_avant_tout_calcul(tmp_path, source):  # noqa: F811
    with pytest.raises(ValueError, match="illisible"):
        Config(source=str(source), cible=str(tmp_path / "c"), fichier_termes=str(tmp_path / "absent.txt")).verifier()


def test_deux_termes_sur_le_meme_empan_ne_plantent_pas():
    """Deux termes à une faute du même mot, même écart et mêmes bornes : le tri comparait les objets Terme (TypeError)."""
    from tronconneur.termes import Termes
    d = Termes(["Martin", "Mortin"]).detecter("bonjour Mertin")
    assert [(x.categorie, x.texte) for x in d] == [("terme", "Mertin")]
