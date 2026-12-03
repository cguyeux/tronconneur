"""Restauration des réglages dans un vrai navigateur (P1.37) ; sauté sans Playwright ni Google Chrome."""
import json
import threading
from http.server import ThreadingHTTPServer

import pytest

from tronconneur import catalogue
from tronconneur.serveur import Application, fabriquer_handler

sync_api = pytest.importorskip("playwright.sync_api")

ETAT = "() => ({profil: profil.value, asr: asr.value, lid: lid.value, faisceau: beam_size.value})"


@pytest.fixture
def adresse(tmp_path, monkeypatch):
    modeles = tmp_path / "modeles"
    for mid in catalogue.MODELES:  # modèles factices : seule la présence est testée
        d = modeles / mid
        d.mkdir(parents=True)
        (d / "x").write_text("x")
        (d / ".complet").write_text(json.dumps({"sha256": {"x": ""}, "taille_octets": 1}))
    monkeypatch.setenv("TRONCONNEUR_MODELES", str(modeles))
    monkeypatch.setenv("TRONCONNEUR_REGLAGES", str(tmp_path / ".reglages.json"))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), fabriquer_handler(Application("jeton-test"), {}))
    srv.RequestHandlerClass  # le port n'est connu qu'ici
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


def _reglages(profil):
    return next(p for p in catalogue.PROFILS if p.id == profil).reglages()


def _incoherente():
    """État écrit par la 0.3.0a6 : nom et faisceau du profil « base », modèles du profil « cpu »."""
    return {**_reglages("cpu"), "beam_size": _reglages("base")["beam_size"], "profil": "base"}


def _page_lancement(adresse, memoire=None):
    """Ouvre la page dans un navigateur neuf, avec ou sans mémoire locale, et rend l'état des listes."""
    with sync_api.sync_playwright() as p:
        try:
            navigateur = p.chromium.launch(channel="chrome", headless=True)
        except sync_api.Error as e:
            pytest.skip(f"Google Chrome indisponible : {e}")
        page = navigateur.new_page()
        erreurs = []
        page.on("pageerror", lambda e: erreurs.append(str(e)))
        if memoire is not None:
            page.add_init_script(f"localStorage.setItem('tronconneur.reglages', {json.dumps(json.dumps(memoire))})")
        page.goto(f"http://127.0.0.1:{adresse}/lancement.html?t=jeton-test")
        page.wait_for_load_state("networkidle")
        page.wait_for_function("() => document.querySelector('#asr option')")
        etat = page.evaluate(ETAT)
        navigateur.close()
    assert erreurs == []
    return etat


def _duree_min(adresse, memoire=None):
    """Valeur du champ « durée minimale d'écoute » et réglage envoyé au lancement (P1.40)."""
    with sync_api.sync_playwright() as p:
        try:
            navigateur = p.chromium.launch(channel="chrome", headless=True)
        except sync_api.Error as e:
            pytest.skip(f"Google Chrome indisponible : {e}")
        page = navigateur.new_page()
        erreurs = []
        page.on("pageerror", lambda e: erreurs.append(str(e)))
        if memoire is not None:
            page.add_init_script(f"localStorage.setItem('tronconneur.reglages', {json.dumps(json.dumps(memoire))})")
        page.goto(f"http://127.0.0.1:{adresse}/lancement.html?t=jeton-test")
        page.wait_for_load_state("networkidle")
        page.wait_for_function("() => document.querySelector('#asr option')")
        valeur = page.evaluate("() => [duree_min.value, config().duree_min_s]")
        navigateur.close()
    assert erreurs == []
    return valeur


def test_duree_min_defaut_et_memoire(adresse):
    assert _duree_min(adresse) == ["3", 3]                                  # défaut de l'outil, sans mémoire
    assert _duree_min(adresse, {**_reglages("cpu"), "duree_min_s": 1.5}) == ["1.5", 1.5]
    assert _duree_min(adresse, _incoherente()) == ["3", 3]                  # mémoire d'une version sans le champ


def _attendu(profil):
    r = _reglages(profil)
    return {"profil": profil, "asr": r["asr"], "lid": r["lid"], "faisceau": str(r["beam_size"])}


def test_memoire_incoherente_reappliquee(adresse):
    assert _page_lancement(adresse, _incoherente()) == _attendu("base")


def test_reglages_administrateur_incoherents_reappliques(adresse, tmp_path):
    (tmp_path / ".reglages.json").write_text(json.dumps(_incoherente()), encoding="utf-8")
    assert _page_lancement(adresse) == _attendu("base")


def test_profil_inconnu_repasse_en_choix_libre(adresse):
    etat = _page_lancement(adresse, {**_reglages("cpu"), "profil": "disparu"})
    assert etat["profil"] == "" and etat["asr"] == _reglages("cpu")["asr"]


def test_profil_indisponible_repasse_en_choix_libre(adresse, tmp_path):
    asr = _reglages("cpu")["asr"]
    modele = next(o for o in catalogue.options("asr", "portable") if o.id == asr).modeles[0]
    (tmp_path / "modeles" / modele / ".complet").unlink()  # le catalogue est relu à chaque requête
    etat = _page_lancement(adresse, {**_reglages("base"), "profil": "cpu"})
    assert etat["profil"] == ""
