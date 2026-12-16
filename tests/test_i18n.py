"""Langues de l'interface (P1.44) : mêmes clés partout, aucune clé utilisée qui manque, français accordé au code Python."""
import ast
import inspect
import json
import re
from html.parser import HTMLParser

import pytest

from tronconneur import whisper
from tronconneur.catalogue import OPTIONS, PROFILS
from tronconneur.identifiants import CATEGORIES, decider
from tronconneur.langues import AUTRE, LANGUES
from tronconneur.pipeline import ETAPES, Etat
from tronconneur.serveur import WEB
from tronconneur.sortie import MOTIFS_INVALIDATION
from tronconneur.textes import Texte, de_exception, joint, structure

PAGES = ("lancement.html", "validation.html")
TEXTES = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in (WEB / "i18n").glob("*.json")}
FR = TEXTES["fr"]
SOURCES = sorted((WEB.parent).glob("*.py"))


def _champs(modele):
    return sorted(re.findall(r"\{(\w+)\}", modele))


def _balises(modele):
    return sorted(re.findall(r"</?[a-z]+[^>]*>", modele))


def test_quatre_langues():
    assert sorted(TEXTES) == ["en", "es", "fr", "pt"]


@pytest.mark.parametrize("langue", ["pt", "es", "en"])
def test_memes_cles_champs_et_balises_que_le_francais(langue):
    autre = TEXTES[langue]
    assert sorted(FR.keys() - autre.keys()) == [] and sorted(autre.keys() - FR.keys()) == []
    assert [k for k in FR if _champs(FR[k]) != _champs(autre[k])] == []
    assert [k for k in FR if _balises(FR[k]) != _balises(autre[k])] == []
    assert [k for k in FR if not autre[k].strip()] == []


class _Page(HTMLParser):
    """Clés citées par une page, et texte écrit en dur dans la page."""

    def __init__(self):
        super().__init__()
        self.cles, self.en_dur, self.pile = [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for nom in ("data-i18n", "data-i18n-html"):
            if nom in a:
                self.cles.append(a[nom])
        self.cles += [p.split(":")[1] for p in a.get("data-i18n-attr", "").split()]
        for nom in ("placeholder", "title", "aria-label", "alt"):
            if nom in a:
                self.en_dur.append(a[nom])
        self.pile.append(tag)

    def handle_endtag(self, tag):
        while self.pile and self.pile.pop() != tag:
            pass

    def handle_data(self, data):
        # formats de fichier et symboles : rien à traduire
        if self.pile and self.pile[-1] != "option" and re.search(r"[^\W\d_]{2}", data):
            self.en_dur.append(data.strip())
        elif self.pile and self.pile[-1] == "option" and data.strip() not in ("", "wav", "mp3"):
            self.en_dur.append(data.strip())


@pytest.mark.parametrize("nom", PAGES)
def test_pages_sans_texte_en_dur_et_cles_presentes(nom):
    p = _Page()
    p.feed((WEB / nom).read_text(encoding="utf-8"))
    assert p.cles and [c for c in p.cles if c not in FR] == []
    assert p.en_dur == []


def test_cles_des_scripts_presentes():
    """Toute chaîne littérale « ui.… », « opt.… », etc. des scripts est une clé. Les clés composées (`cat.${code}.nom`)
    sont couvertes par le test du catalogue."""
    motif = re.compile(r"""["'`]((?:ui|srv|opt|profil|cat|langue|motif|etape|source|ecart)\.[\w.-]*\w)["'`]""")
    cles = {c for f in WEB.glob("*.js") for c in motif.findall(f.read_text(encoding="utf-8"))}
    assert len(cles) > 80 and sorted(cles - FR.keys()) == []


def test_cles_du_catalogue_accordees_au_python():
    attendu = {}
    for o in OPTIONS:
        attendu[f"opt.{o.id}.libelle"] = o.libelle
        if o.note:
            attendu[f"opt.{o.id}.note"] = o.note
    for p in PROFILS:
        attendu |= {f"profil.{p.id}.{c}": getattr(p, c) for c in ("libelle", "materiel", "note")}
    for code, desc in CATEGORIES.items():
        attendu |= {f"cat.{code}.nom": code, f"cat.{code}.desc": desc}
    attendu |= {f"langue.{c}": n for c, n in LANGUES.items()} | {f"langue.{AUTRE}": AUTRE}
    attendu |= {f"motif.{k}": v for k, v in MOTIFS_INVALIDATION.items()}
    attendu |= {f"etape.{k}": v for k, v, _ in ETAPES}
    assert {k: FR.get(k) for k in attendu} == attendu


def test_motifs_d_ecart_tous_traduits():
    hallucinations = {n.value.value for n in ast.walk(ast.parse(inspect.getsource(whisper.motif_hallucination)))
                      if isinstance(n, ast.Return) and isinstance(n.value, ast.Constant) and n.value.value}
    assert hallucinations
    v = decider({"hallucination": None, "confiance": 0.0}, [], parole_max=0.0, duree_s=0.1)
    codes = set(v.motifs) | {f"transcription:{h}" for h in hallucinations}
    assert sorted(f"ecart.{c.replace(':', '.')}" for c in codes if f"ecart.{c.replace(':', '.')}" not in FR) == []
    assert "ecart.entite" in FR and "cat.terme.nom" in FR


def test_messages_du_serveur_accordes_au_francais():
    """Chaque `Texte("clé", "modèle")` du code a sa clé dans fr.json, avec le même modèle et les mêmes paramètres."""
    vus = {}
    for f in SOURCES:
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "Texte" and isinstance(n.args[0], ast.Constant):
                cle, modele = n.args[0].value, n.args[1].value
                assert vus.setdefault(cle, modele) == modele, cle
                assert sorted(k.arg for k in n.keywords) == sorted(set(_champs(modele))), cle
                assert "{" not in re.sub(r"\{\w+\}", "", modele), f"{cle} : ni format ni conversion"
    assert len(vus) > 80 and {k: FR.get(k) for k in vus} == vus
    assert sorted(k for k in FR if k.startswith("srv.") and k not in vus) == []


def test_texte_reste_la_chaine_francaise():
    motif = Texte("srv.modele_absent", "modèle absent : {modeles}", modeles="x")
    e = ValueError(Texte("srv.cfg.option_indisponible", "option {option} indisponible : {motif}", option="o", motif=motif))
    assert str(e) == "option o indisponible : modèle absent : x"
    assert json.dumps(motif, ensure_ascii=False) == '"modèle absent : x"'
    assert de_exception(e)["params"]["motif"] == {"cle": "srv.modele_absent", "params": {"modeles": "x"}}
    assert de_exception(OSError(2, "système")) is None
    assert structure(joint("a ", motif))["params"]["parties"]["liste"][0] == "a "


def test_journal_et_etape_publies_avec_leur_cle():
    etat = Etat()
    etat.log("x=1 : brut")
    etat.log(Texte("srv.aucun_audio", "aucun fichier audio dans la source"))
    etat.maj(etape=3, libelle=ETAPES[3][1])
    s = etat.instantane()
    assert [ligne.split(" ", 1)[1] for ligne in s["journal"]] == ["x=1 : brut", "aucun fichier audio dans la source"]
    assert [r and r["cle"] for _, r in s["journal_i18n"]] == [None, "srv.aucun_audio"]
    assert s["etape_cle"] == "asr" and s["etape_libelle"] == "Transcription"
