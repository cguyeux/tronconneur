"""P1.33 : repêchage d'un tronçon écarté (classes A et B) par double écoute, et catégories âge et date obligatoires."""
import json

import pytest

from tronconneur.identifiants import CATEGORIES_OBLIGATOIRES, classe_ecart
from tronconneur.pipeline import Config
from tronconneur.sortie import appliquer_repechage, ecrire_json, lire_manifeste, repeche_acquis


def ent(cat, src="gliner"):
    return {"categorie": cat, "texte": "x", "source": src}


@pytest.mark.parametrize("motifs,entites,attendu", [
    ([], [], None),
    (["confiance_asr_basse"], [], "A"),
    (["transcription:sans_parole"], [], "A"),
    (["entite:personne"], [ent("personne")], "B"),
    (["entite:adresse"], [ent("adresse")], "B_autre"),
    (["entite:telephone"], [ent("telephone", "regles")], "C"),
    (["entite:personne", "entite:adresse"], [ent("personne"), ent("adresse")], "D"),
    (["entite:personne"], [ent("personne"), ent("personne")], "D"),
])
def test_classe_ecart(motifs, entites, attendu):
    assert classe_ecart(motifs, entites) == attendu


def test_age_et_date_ne_se_decochent_pas():
    assert set(CATEGORIES_OBLIGATOIRES) == {"age", "date"}
    c = Config(source="s", cible="c", categories=["personne", "adresse", "telephone"])
    assert {"age", "date"} <= set(c.categories) and "personne" in c.categories
    assert "maladie" not in Config(source="s", cible="c", categories=["personne"]).categories


def _cible(tmp_path, classe="A", statut="non_anonymise"):
    d = tmp_path / "cible"
    (d / "fr" / "non_anonymise").mkdir(parents=True)
    (d / "fr" / "non_anonymise" / "tronçon_1_1.wav").write_bytes(b"RIFF")
    (d / "fr" / "non_anonymise" / "tronçon_1_1.txt").write_text("bonjour\n", encoding="utf-8")
    t = {"nom": "tronçon_1_1", "x": 1, "y": 1, "ext": "wav", "langue": "fr", "statut": statut, "motifs": ["confiance_asr_basse"],
         "entites": [], "debut": 0.0, "fin": 2.0, "texte": "bonjour", "validation": None, "classe_ecart": classe}
    ecrire_json(d / "manifeste.json", {"config": {}, "sources": [], "troncons": [t]})
    return d


def test_repeche_acquis():
    v = lambda *ds: {str(i): {"decision": x} for i, x in enumerate(ds)}  # noqa: E731
    assert not repeche_acquis(None) and not repeche_acquis(v("sans_identifiant"))
    assert repeche_acquis(v("sans_identifiant", "sans_identifiant"))
    assert not repeche_acquis(v("sans_identifiant", "sans_identifiant", "avec_identifiant"))


def test_double_ecoute_repeche_puis_defait(tmp_path):
    d = _cible(tmp_path)
    t = appliquer_repechage(d, "tronçon_1_1", "sans_identifiant", "Rawi")
    assert not t.get("repeche") and (d / "fr" / "non_anonymise" / "tronçon_1_1.wav").exists()
    # le même écouteur ne vaut pas deux oreilles, même sous une autre casse ou avec des espaces
    t = appliquer_repechage(d, "tronçon_1_1", "sans_identifiant", "  rawi ")
    assert not t.get("repeche") and not (d / "final").exists()
    t = appliquer_repechage(d, "tronçon_1_1", "sans_identifiant", "Guillaume")
    assert t["repeche"] and t["validation"] == "valide" and t["statut"] == "non_anonymise"
    assert (d / "final" / "fr" / "tronçon_1_1.wav").exists() and (d / "final" / "fr" / "tronçon_1_1.txt").exists()
    assert not (d / "fr" / "non_anonymise" / "tronçon_1_1.wav").exists()
    assert "tronçon_1_1" in (d / "final" / "README.md").read_text(encoding="utf-8")
    # un avis contraire ramène le tronçon dans non_anonymise/ : réversible, rien n'est supprimé
    t = appliquer_repechage(d, "tronçon_1_1", "avec_identifiant", "Soumia")
    assert not t.get("repeche") and t["validation"] is None
    assert (d / "fr" / "non_anonymise" / "tronçon_1_1.wav").exists() and not (d / "final" / "fr" / "tronçon_1_1.wav").exists()
    # retirer l'avis contraire rétablit la double écoute acquise
    t = appliquer_repechage(d, "tronçon_1_1", "annuler", "Soumia")
    assert t["repeche"] and (d / "final" / "fr" / "tronçon_1_1.wav").exists()
    lignes = [json.loads(l) for l in (d / "repechage.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [l["repeche"] for l in lignes] == [False, False, True, False, True]
    assert lire_manifeste(d)["troncons"][0]["repeche"] is True


@pytest.mark.parametrize("classe", ["C", "D", "B_autre", None])
def test_classes_non_repechables(tmp_path, classe):
    d = _cible(tmp_path, classe=classe)
    with pytest.raises(ValueError):
        appliquer_repechage(d, "tronçon_1_1", "sans_identifiant", "Rawi")


def test_auteur_obligatoire_et_retenu_refuse(tmp_path):
    with pytest.raises(ValueError):
        appliquer_repechage(_cible(tmp_path), "tronçon_1_1", "sans_identifiant", "  ")
    with pytest.raises(ValueError):
        appliquer_repechage(_cible(tmp_path / "b", statut="anonymise"), "tronçon_1_1", "sans_identifiant", "Rawi")


def test_route_http_repechage(tmp_path):
    """Les boutons de l'onglet des écartés : POST /api/repechage avec jeton, deux auteurs, bascule dans final/."""
    import threading
    import urllib.error
    import urllib.request
    from http.server import ThreadingHTTPServer

    from tronconneur.serveur import Application, fabriquer_handler
    d = _cible(tmp_path)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), fabriquer_handler(Application("jeton-test"), {}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/api/repechage"

    def poster(auteur, jeton="jeton-test"):
        corps = json.dumps({"cible": str(d), "nom": "tronçon_1_1", "decision": "sans_identifiant", "auteur": auteur})
        req = urllib.request.Request(url, corps.encode(), {"Content-Type": "application/json", "X-Jeton": jeton})
        with urllib.request.urlopen(req) as r:
            return json.load(r)

    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            poster("Rawi", jeton="faux")
        assert e.value.code == 403
        assert not poster("Rawi")["repeche"]
        r = poster("Soumia")
        assert r["repeche"] and r["fichier"] == "final/fr/tronçon_1_1.wav" and len(r["repechage"]) == 2
    finally:
        srv.shutdown()
        srv.server_close()
