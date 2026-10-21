"""Corpus consolidé (P1.16) : refusion des tronçons validés voisins en recoupant la SOURCE, garde-fous sur l'écart et sur le
texte joint. Silero et le détecteur sont factices ; l'audio est synthétique."""
import json

import numpy as np
import pytest

from test_pipeline import FauxWhisper, _cfg, _executer, sans_modeles, source  # noqa: F401

from tronconneur import audio, catalogue
from tronconneur.consolidation import consolider, groupes_candidats
from tronconneur.sortie import appliquer_decision, lire_manifeste


def T(y, debut, fin, validation="valide", langue="fr", x=0):
    return {"nom": f"tronçon_{x}_{y}", "x": x, "y": y, "debut": debut, "fin": fin, "validation": validation,
            "langue": langue, "ext": "wav", "texte": f"t{y}"}


def test_groupes_suites_consecutives():
    ts = [T(1, 0, 3), T(2, 3, 6), T(3, 6, 9, validation=None), T(4, 9, 12), T(5, 12.5, 15), T(6, 15, 18)]
    g = groupes_candidats(ts)
    assert [[t["y"] for t in x] for x in g] == [[1, 2], [4, 5, 6]]


def test_un_tronçon_ecarte_entre_deux_valides_les_separe_meme_sans_trou():
    ts = [T(1, 0, 3), T(2, 3, 6, validation="invalide"), T(3, 6, 9)]
    assert [[t["y"] for t in x] for x in groupes_candidats(ts)] == [[1], [3]]


def test_ecart_trop_long_langue_et_duree_maximale():
    assert len(groupes_candidats([T(1, 0, 3), T(2, 6, 9)], ecart_max_s=2.0)) == 2
    assert len(groupes_candidats([T(1, 0, 3), T(2, 3, 6, langue="en")])) == 2
    ts = [T(y, 10 * (y - 1), 10 * y) for y in range(1, 6)]
    assert [len(x) for x in groupes_candidats(ts, duree_max_s=30)] == [3, 2]
    assert [len(x) for x in groupes_candidats(ts, duree_max_s=0)] == [5]


def test_ecart_avec_parole_refuse_et_ecart_nul_sans_mesure():
    appels = []

    def ok(a, b):
        appels.append((a["y"], b["y"]))
        return False
    ts = [T(1, 0, 3), T(2, 3, 6), T(3, 7, 9)]
    g = groupes_candidats(ts, ecart_ok=ok)
    assert [[t["y"] for t in x] for x in g] == [[1, 2], [3]] and appels == [(2, 3)]


class FauxVad:
    def __init__(self, valeur=0.0):
        self.valeur, self.appels = valeur, 0

    def probas(self, x):
        self.appels += 1
        return [0.0, self.valeur, 0.0]


class FauxDet:
    def __init__(self, trouve=()):
        self.trouve, self.textes = trouve, []

    def detecter(self, texte):
        self.textes.append(texte)
        from tronconneur import regles
        return [regles.Detection("adresse", 0, 3, "rue", "gliner", 0.9, "street address")] if any(m in texte for m in self.trouve) else []


@pytest.fixture
def cible_validee(tmp_path, source, sans_modeles, monkeypatch):
    """Trois tronçons (a.wav : deux, b.wav : un), tous validés."""
    cible = tmp_path / "cible"
    man = _executer(monkeypatch, _cfg(source, cible), FauxWhisper(["il est tombé", "la porte est ouverte", "tout va bien"]))
    for t in man["troncons"]:
        appliquer_decision(cible, t["nom"], "valide")
    return cible


def test_consolider_recoupe_la_source_et_ne_recolle_pas(cible_validee, monkeypatch):
    man = lire_manifeste(cible_validee)
    x2 = next(x for x in {t["x"] for t in man["troncons"]} if sum(t["x"] == x for t in man["troncons"]) == 2)
    a = [t for t in man["troncons"] if t["x"] == x2]
    assert len(a) == 2 and a[1]["y"] == a[0]["y"] + 1
    b = consolider(cible_validee, vad=FauxVad(), detecteur=FauxDet(), ecart_max_s=10.0, journal=lambda m: None)
    m = json.loads((cible_validee / "consolide" / "manifeste.json").read_text(encoding="utf-8"))
    assert b["n_troncons_valides"] == 3 and b["n_enregistrements"] == 2 and b["n_fusionnes"] == 1
    r = next(e for e in m["enregistrements"] if len(e["troncons"]) == 2)
    assert r["troncons"] == [a[0]["nom"], a[1]["nom"]] and r["debut"] == a[0]["debut"] and r["fin"] == a[1]["fin"]
    assert r["texte"] == "il est tombé la porte est ouverte"
    x, sr = audio.charger(cible_validee / "consolide" / "fr" / f"{r['nom']}.wav", None)
    src, sr2 = audio.charger(next(s["chemin"] for s in man["sources"] if s["x"] == x2), None)
    ref = src[int(r["debut"] * sr2): int(r["fin"] * sr2)]
    assert len(x) == len(ref) and np.max(np.abs(x - ref)) < 1e-3             # tranche de la source, y compris l'écart
    assert (cible_validee / "consolide" / "README.md").exists()
    assert "chemin" not in json.dumps(m) and str(cible_validee.parent) not in json.dumps(m)


def test_consolider_ecart_avec_parole_ne_joint_pas(cible_validee):
    b = consolider(cible_validee, vad=FauxVad(valeur=0.9), detecteur=FauxDet(), ecart_max_s=10.0, journal=lambda m: None)
    assert b["n_enregistrements"] == 3 and b["n_fusionnes"] == 0 and b["refus"]["ecart_parole"] == 1


def test_consolider_entite_a_la_jointure_defait_la_fusion(cible_validee):
    det = FauxDet(trouve=("tombé la porte",))
    b = consolider(cible_validee, vad=FauxVad(), detecteur=det, ecart_max_s=10.0, journal=lambda m: None)
    assert b["n_enregistrements"] == 3 and b["refus"]["frontiere_entite"] == 1
    assert b["frontieres_suspectes"][0]["entites"][0]["categorie"] == "adresse"


def test_consolider_sans_validation_refuse(tmp_path, source, sans_modeles, monkeypatch):
    cible = tmp_path / "cible"
    _executer(monkeypatch, _cfg(source, cible), FauxWhisper(["a", "b", "c"]))
    with pytest.raises(ValueError, match="aucun tronçon validé"):
        consolider(cible, vad=FauxVad(), detecteur=FauxDet())


def test_consolider_deux_fois_met_l_ancien_de_cote(cible_validee):
    for _ in range(2):
        consolider(cible_validee, vad=FauxVad(), detecteur=FauxDet(), ecart_max_s=10.0, journal=lambda m: None)
    assert len(list((cible_validee / ".travail").glob("consolide.*"))) == 1
    assert (cible_validee / "consolide" / "manifeste.json").exists()


def test_route_http_consolider(cible_validee, monkeypatch):
    """Le bouton de la page de validation : POST /api/consolider, avec jeton, rend le bilan et écrit consolide/."""
    import threading
    import urllib.error
    import urllib.request
    from http.server import ThreadingHTTPServer
    from tronconneur import consolidation
    from tronconneur.serveur import Application, fabriquer_handler
    monkeypatch.setattr(consolidation, "_silero", lambda cfg: FauxVad())
    monkeypatch.setattr(consolidation, "_detecteur", lambda cfg: FauxDet())
    srv = ThreadingHTTPServer(("127.0.0.1", 0), fabriquer_handler(Application("jeton-test"), {}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    corps = json.dumps({"cible": str(cible_validee)}).encode()
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(urllib.request.Request(base + "/api/consolider", corps, {"Content-Type": "application/json"}))
        assert e.value.code == 403
        req = urllib.request.Request(base + "/api/consolider", corps, {"Content-Type": "application/json", "X-Jeton": "jeton-test"})
        with urllib.request.urlopen(req) as r:
            d = json.loads(r.read())
    finally:
        srv.shutdown()
    assert d["n_troncons_valides"] == 3 and d["n_enregistrements"] == 2 and d["n_fusionnes"] == 1
    assert d["refus"] == {"ecart_parole": 0, "frontiere_entite": 0} and d["dossier"] == "consolide/"
    assert (cible_validee / "consolide" / "manifeste.json").exists()
