"""Tests des fichiers : inventaire, audio, manifeste, README, validation par bascule, serveur."""
import os
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest

from tronconneur import audio
from tronconneur.inventaire import inventorier
from tronconneur.serveur import Application, fabriquer_handler, lister_dossier
from tronconneur.sortie import appliquer_decision, ecrire_json, ecrire_readme, lire_manifeste, nom_troncon


def _sinus(sr=8000, s=1.0, f=440.0):
    t = np.arange(int(sr * s)) / sr
    return (0.3 * np.sin(2 * np.pi * f * t)).astype(np.float32)


@pytest.mark.parametrize("ext,sr", [("wav", 8000), ("mp3", 16000)])
def test_audio_aller_retour(tmp_path, ext, sr):
    p = tmp_path / f"a.{ext}"
    audio.ecrire(p, _sinus(sr), sr)
    x, sr2 = audio.charger(p, None)
    assert sr2 == sr and abs(len(x) / sr - 1.0) < 0.1
    x16, s16 = audio.charger(p)
    assert s16 == 16000 and abs(len(x16) / 16000 - 1.0) < 0.1


def test_inventaire_doublons_et_ordre(tmp_path):
    (tmp_path / "b").mkdir()
    audio.ecrire(tmp_path / "Zeta.wav", _sinus(), 8000)
    audio.ecrire(tmp_path / "b" / "alpha.wav", _sinus(f=300), 8000)
    (tmp_path / "copie.wav").write_bytes((tmp_path / "Zeta.wav").read_bytes())
    (tmp_path / ".cache").mkdir()
    audio.ecrire(tmp_path / ".cache" / "cache.wav", _sinus(f=200), 8000)
    (tmp_path / "notes.txt").write_text("x")
    srcs = inventorier(tmp_path)
    assert [s.relatif for s in srcs] == ["b/alpha.wav", "copie.wav"]
    assert [s.x for s in srcs] == [1, 2] and srcs[1].doublons == ["Zeta.wav"]


def _cible(tmp_path) -> Path:
    c = tmp_path / "cible"
    (c / "fr" / "anonymise").mkdir(parents=True)
    (c / "fr" / "non_anonymise").mkdir(parents=True)
    tr = []
    for y, statut in ((1, "anonymise"), (2, "non_anonymise")):
        nom = nom_troncon(1, y)
        audio.ecrire(c / "fr" / statut / f"{nom}.wav", _sinus(), 8000)
        (c / "fr" / statut / f"{nom}.txt").write_text("bonjour\n", encoding="utf-8")
        tr.append({"nom": nom, "x": 1, "y": y, "ext": "wav", "debut": 0.0, "fin": 1.0, "locuteur": None, "langue": "fr",
                   "langue_appel": "fr", "mixte": False, "statut": statut, "motifs": [] if y == 1 else ["entite:personne"],
                   "entites": [], "texte": "bonjour", "confiance": 0.9, "validation": None, "valide_le": None})
    man = {"version": 1, "outil": "test", "cree": "2026-10-14", "config": {"mode": "portable", "langues": ["fr"]},
           "sources": [{"x": 1, "relatif": "appel.wav", "sha256": "0" * 64, "duree_s": 1.0, "doublons": [],
                        "langue": "fr", "langue_info": {"confiance": 0.99}}],
           "troncons": tr}
    ecrire_json(c / "manifeste.json", man)
    ecrire_readme(c, man)
    return c


def test_validation_bascule_sans_copie(tmp_path):
    c = _cible(tmp_path)
    n = nom_troncon(1, 1)
    appliquer_decision(c, n, "valide")
    assert (c / "final" / "fr" / f"{n}.wav").exists() and not (c / "fr" / "anonymise" / f"{n}.wav").exists()
    assert "appel.wav" not in (c / "final" / "README.md").read_text(encoding="utf-8")       # pas de chemin source
    appliquer_decision(c, n, "invalide")
    assert (c / "fr" / "rejete" / f"{n}.txt").exists() and not (c / "final" / "fr" / f"{n}.wav").exists()
    appliquer_decision(c, n, "annuler")
    assert (c / "fr" / "anonymise" / f"{n}.wav").exists()
    appliquer_decision(c, n, "annuler")                                                    # idempotent
    man = lire_manifeste(c)
    assert man["troncons"][0]["validation"] is None
    lignes = (c / "validation.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lignes) == 3
    assert "appel.wav" in (c / "README.md").read_text(encoding="utf-8")


def test_validation_refuse_non_anonymise(tmp_path):
    c = _cible(tmp_path)
    with pytest.raises(ValueError):
        appliquer_decision(c, nom_troncon(1, 2), "valide")


# ---------- serveur ----------
@pytest.fixture
def serveur(tmp_path):
    app = Application("jeton-test")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), fabriquer_handler(app, {}))
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", app
    srv.shutdown()


def _get(url, entetes=None):
    req = urllib.request.Request(url, headers=entetes or {})
    with urllib.request.urlopen(req) as r:
        return r.status, r.read(), dict(r.headers)


def test_serveur_exige_le_jeton(serveur):
    base, _ = serveur
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(base + "/api/catalogue")
    assert e.value.code == 403
    st, corps, _ = _get(base + "/api/catalogue", {"X-Jeton": "jeton-test"})
    assert st == 200 and "etapes" in json.loads(corps)


def test_serveur_refuse_un_hote_etranger(serveur):
    base, _ = serveur
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(base + "/api/catalogue", {"X-Jeton": "jeton-test", "Host": "evil.example"})
    assert e.value.code == 403


def test_serveur_audio_range_et_confinement(serveur, tmp_path):
    base, _ = serveur
    c = _cible(tmp_path)
    from urllib.parse import quote
    f = quote(f"fr/anonymise/{nom_troncon(1, 1)}.wav")
    st, corps, h = _get(f"{base}/audio?t=jeton-test&cible={quote(str(c))}&f={f}", {"Range": "bytes=0-9"})
    assert st == 206 and len(corps) == 10 and h["Content-Range"].startswith("bytes 0-9/")
    (tmp_path / "secret.txt").write_text("x")
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(f"{base}/audio?t=jeton-test&cible={quote(str(c))}&f={quote('../secret.txt')}")
    assert e.value.code == 404


def test_serveur_statique_confine(serveur):
    base, _ = serveur
    st, corps, _ = _get(base + "/lancement.html")
    assert st == 200 and b"Go" in corps
    with pytest.raises(urllib.error.HTTPError):
        _get(base + "/../serveur.py")


def test_lister_dossier(tmp_path):
    (tmp_path / "sous").mkdir()
    audio.ecrire(tmp_path / "a.wav", _sinus(), 8000)
    d = lister_dossier(str(tmp_path))
    assert d["n_audio"] == 1 and [x["nom"] for x in d["dossiers"]] == ["sous"]


def test_config_refuse_une_cible_dans_la_source(tmp_path, monkeypatch):
    from tronconneur import catalogue
    from tronconneur.pipeline import Config
    monkeypatch.setattr(catalogue, "option_disponible", lambda o: (True, ""))
    cfg = Config(source=str(tmp_path), cible=str(tmp_path / "sortie"), identifiants="id-regles", vad="vad-energie",
                 lid="lid-whisper-small", asr="asr-whisper-small")
    with pytest.raises(ValueError, match="cible"):
        cfg.verifier()


def test_serveur_accepte_un_hote_declare_mais_garde_le_jeton(tmp_path):
    app = Application("jeton-test", ("tronconneur.sdis01.local",))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), fabriquer_handler(app, {}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        st, _, _ = _get(base + "/api/catalogue", {"X-Jeton": "jeton-test", "Host": "tronconneur.sdis01.local:8080"})
        assert st == 200
        with pytest.raises(urllib.error.HTTPError) as e:                      # hôte déclaré, mais pas de jeton
            _get(base + "/api/catalogue", {"Host": "tronconneur.sdis01.local"})
        assert e.value.code == 403
        with pytest.raises(urllib.error.HTTPError) as e:                      # hôte non déclaré
            _get(base + "/api/catalogue", {"X-Jeton": "jeton-test", "Host": "evil.example"})
        assert e.value.code == 403
    finally:
        srv.shutdown()


def test_racines_et_dossiers_defaut_par_environnement(tmp_path, monkeypatch):
    from tronconneur.serveur import racines
    monkeypatch.setenv("TRONCONNEUR_RACINES", f"{tmp_path}{os.pathsep}/inexistant/xyz")
    assert [r["chemin"] for r in racines()] == [str(tmp_path)]
    monkeypatch.setenv("TRONCONNEUR_SOURCE_DEFAUT", "/donnees/source")
    monkeypatch.setenv("TRONCONNEUR_CIBLE_DEFAUT", "/donnees/cible/passe-1")
    assert Application("j").catalogue()["dossiers_defaut"] == {"source": "/donnees/source", "cible": "/donnees/cible/passe-1"}
    monkeypatch.delenv("TRONCONNEUR_RACINES")
    assert racines()[0]["nom"] == "Dossier personnel"
