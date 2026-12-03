"""Dépôt depuis l'interface et réglages de la page administrateur (P1.32)."""
import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from http.server import ThreadingHTTPServer

import pytest

from tronconneur import depot
from tronconneur.serveur import Application, fabriquer_handler


@pytest.fixture
def racine(tmp_path, monkeypatch):
    d = tmp_path / "source" / "depot"
    d.mkdir(parents=True)
    monkeypatch.setenv("TRONCONNEUR_DEPOT", str(d))
    monkeypatch.setenv("TRONCONNEUR_REGLAGES", str(tmp_path / "cible" / ".reglages.json"))
    return d


@contextmanager
def serveur():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), fabriquer_handler(Application("jeton-test"), {}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def appeler(chemin, corps=None, jeton="jeton-test"):
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{chemin}", corps, {"X-Jeton": jeton})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    try:
        yield appeler
    finally:
        srv.shutdown()
        srv.server_close()


def route(lot, nom):
    return "/api/deposer?" + urllib.parse.urlencode({"lot": lot, "nom": nom})


def test_depot_http(racine):
    contenu = bytes(range(256)) * 20000                     # 5 Mo : plusieurs blocs de lecture
    with serveur() as appeler:
        assert appeler(route("lot 1", "appel é.WAV"), b"xx", jeton="faux")[0] == 403   # petit corps : un jeton faux ne se lit pas
        assert not any(racine.iterdir())
        code, r = appeler(route("lot 1", "appel é.WAV"), contenu)
        assert code == 200 and not r["deja"] and r["dossier"] == str(racine / "lot 1")
        assert (racine / "lot 1" / "appel é.WAV").read_bytes() == contenu
        assert appeler(route("lot 1", "appel é.WAV"), contenu)[1]["deja"]          # renvoyer le même est sans effet
        code, r = appeler(route("lot 1", "appel é.WAV"), contenu[::-1])             # jamais d'écrasement
        assert code == 400 and "différent" in r["erreur"]
        assert (racine / "lot 1" / "appel é.WAV").read_bytes() == contenu
        assert [p.name for p in (racine / "lot 1").iterdir()] == ["appel é.WAV"]   # aucun fichier temporaire laissé


@pytest.mark.parametrize("lot,nom", [("..", "a.wav"), ("a/b", "a.wav"), ("", "a.wav"), (".cache", "a.wav"),
                                     ("lot", "../a.wav"), ("lot", "/etc/a.wav"), ("lot", ".a.wav"), ("lot", "a\\b.wav"),
                                     ("lot", "a\n.wav"), ("lot", "a.sh"), ("lot", "sans_extension")])
def test_depot_refus(racine, lot, nom):
    with serveur() as appeler:
        code, r = appeler(route(lot, nom), b"x" * 3_000_000)          # le motif arrive malgré un corps volumineux
    assert code == 400 and r["erreur"]
    assert not [p for p in racine.parent.rglob("*") if p.is_file()]


def test_depot_vide_lien_et_absent(racine, tmp_path, monkeypatch):
    (tmp_path / "ailleurs").mkdir()
    (racine / "lien").symlink_to(tmp_path / "ailleurs")
    with serveur() as appeler:
        assert appeler(route("lot", "a.wav"), b"")[0] == 400
        assert appeler(route("lien", "a.wav"), b"xx")[0] == 400
        assert not any((tmp_path / "ailleurs").iterdir())
        monkeypatch.delenv("TRONCONNEUR_DEPOT")
        assert appeler(route("lot", "a.wav"), b"xx")[0] == 400
        assert appeler("/api/catalogue")[1]["depot"] == ""


def test_envoi_interrompu(racine):
    import io
    with pytest.raises(ValueError, match="interrompu"):
        depot.deposer("lot", "a.wav", io.BytesIO(b"court"), 100)
    assert not any((racine / "lot").iterdir())


def test_reglages(racine):
    with serveur() as appeler:
        assert appeler("/api/catalogue")[1]["reglages"] is None
        corps = {"profil": "", "categories": ["adresse"], "langues": ["fr"], "seuil_confiance": 1, "beam_size": 1,
                 "source": "/etc", "inconnu": 3}
        code, r = appeler("/api/reglages", json.dumps(corps).encode())
        assert code == 200 and "source" not in r["reglages"] and "inconnu" not in r["reglages"]
        assert appeler("/api/catalogue")[1]["reglages"] == r["reglages"]
        for mauvais in ({"beam_size": "5"}, {"categories": "adresse"}, {"lid_par_troncon": 1}, {"seuil_confiance": True}):
            assert appeler("/api/reglages", json.dumps(mauvais).encode())[0] == 400
        assert appeler("/api/catalogue")[1]["reglages"] == r["reglages"]          # un refus ne change rien
        code, r2 = appeler("/api/reglages", json.dumps({**corps, "duree_min_s": 5}).encode())          # P1.40
        assert code == 200 and r2["reglages"]["duree_min_s"] == 5
        assert appeler("/api/reglages", json.dumps({"duree_min_s": True}).encode())[0] == 400
        assert appeler("/api/reglages", json.dumps({"duree_min_s": "3"}).encode())[0] == 400
        assert appeler("/api/reglages", b"{}", jeton="faux")[0] == 403


def test_chemin_reglages_conteneur(monkeypatch):
    monkeypatch.delenv("TRONCONNEUR_REGLAGES", raising=False)
    monkeypatch.setenv("TRONCONNEUR_CIBLE_DEFAUT", "/donnees/cible/passe-1")
    assert str(depot.chemin_reglages()) == "/donnees/cible/.reglages.json"


def test_liste_de_termes_du_site(racine, tmp_path):
    with serveur() as appeler:
        assert appeler("/api/termes") == (200, {"texte": ""}) and depot.fichier_termes_actif() == ""
        code, r = appeler("/api/termes", json.dumps({"texte": "# bâtiments\nBâtiment 40\n\nMeyrin  # commune\n"}).encode())
        assert code == 200 and r["n"] == 2 and depot.fichier_termes_actif().endswith(".termes.txt")
        assert appeler("/api/termes")[1]["texte"].startswith("# bâtiments")
        avant = depot.lire_termes()
        code, r = appeler("/api/termes", json.dumps({"texte": "Meyrin\nde\n"}).encode())     # terme trop court : refus ligne 2
        assert code == 400 and "ligne 2" in r["erreur"] and depot.lire_termes() == avant
        assert appeler("/api/termes", json.dumps({"texte": 3}).encode())[0] == 400
        assert appeler("/api/termes", b'{"texte": ""}', jeton="faux")[0] == 403
        appeler("/api/termes", json.dumps({"texte": "\n# rien\n"}).encode())
        assert depot.fichier_termes_actif() == ""                                      # liste sans terme : aucune liste
        assert "fichier_termes" not in appeler("/api/reglages", json.dumps({"fichier_termes": "/etc/passwd"}).encode())[1]["reglages"]


def test_lancer_prend_la_liste_du_serveur_jamais_un_chemin_du_navigateur(racine, tmp_path, monkeypatch):
    from tronconneur import serveur as srv
    from tronconneur.pipeline import Config
    vus = []

    class Faux:
        def __init__(self, cfg, etat):
            vus.append(cfg.fichier_termes)

        def executer(self):
            return {}

    monkeypatch.setattr(srv, "Pipeline", Faux)
    monkeypatch.setattr(Config, "verifier", lambda self: None)
    depot.enregistrer_termes("Meyrin\n")
    for corps in ({}, {"fichier_termes": "/etc/passwd"}):
        app = srv.Application("j")
        app.lancer({"source": str(tmp_path), "cible": str(tmp_path / "c"), **corps})
        app.fil.join(5)
    assert vus == [depot.fichier_termes_actif()] * 2 and vus[0].endswith(".termes.txt")
