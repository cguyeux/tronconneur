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


def test_memoire_incoherente_reappliquee(adresse):
    base = next(p for p in catalogue.PROFILS if p.id == "base").reglages()
    cpu = next(p for p in catalogue.PROFILS if p.id == "cpu").reglages()
    incoherente = {**cpu, "beam_size": base["beam_size"], "profil": "base"}  # état écrit par la 0.3.0a6
    with sync_api.sync_playwright() as p:
        try:
            navigateur = p.chromium.launch(channel="chrome", headless=True)
        except sync_api.Error as e:
            pytest.skip(f"Google Chrome indisponible : {e}")
        page = navigateur.new_page()
        page.add_init_script(f"localStorage.setItem('tronconneur.reglages', {json.dumps(json.dumps(incoherente))})")
        page.goto(f"http://127.0.0.1:{adresse}/lancement.html?t=jeton-test")
        page.wait_for_function("() => document.querySelector('#asr option') && profil.value === 'base'")
        etat = page.evaluate(ETAT)
        navigateur.close()
    assert etat == {"profil": "base", "asr": base["asr"], "lid": base["lid"], "faisceau": str(base["beam_size"])}
