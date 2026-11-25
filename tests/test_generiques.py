"""P1.21 : un empan fait uniquement de mots génériques de sa catégorie (« phone », « address », comptage de massage
cardiaque…) n'écarte plus le tronçon ; un seul mot hors lexique, un chiffre ou une valeur le garde."""
import pytest

from tronconneur.gliner_onnx import Empan
from tronconneur.identifiants import DEFAUT, SEUILS_GLINER_CATEGORIE, VERSION_DECISION, Detecteur, en_comptage, \
    etiquettes_gliner, generique, nominatif


@pytest.mark.parametrize("cat,texte", [
    ("telephone", "phone"), ("telephone", "phone number"), ("telephone", "Non-emergency phone number"),
    ("telephone", "1, 2, 3, 4, 5, 6"), ("telephone", "one, two, three, four, five. five"),
    ("telephone", "7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 19, 20, 21, 23"),
    ("telephone", "17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 23, 29, 30"),
    ("age", "how old"), ("age", "How old are you"), ("age", "adult"), ("age", "six kids"), ("age", "one adult"),
    ("age", "13, 14, 15, 16, 17, 18"), ("age", "quel âge"), ("age", "deux enfants"),
    ("adresse", "address"), ("adresse", "street"), ("adresse", "front of the house"), ("adresse", "the back of the house"),
    ("adresse", "second floor"), ("adresse", "what city are you in"), ("adresse", "my house"), ("adresse", "à gauche"),
    ("adresse", "votre adresse"),
    ("maladie", "wound"), ("maladie", "right on the wound"), ("maladie", "severely injured"), ("maladie", "blessure"),
    ("sensible", "my god"), ("sensible", "Oh my god"), ("sensible", "911"), ("sensible", "9-1-1"), ("sensible", "hello?"),
    ("sensible", "white shirt and white pants"), ("sensible", "chemise noire"),
    ("personne", "okay"), ("personne", "D'accord"), ("personne", "d'accord"), ("telephone", "numéro"),
])
def test_empan_generique_ignore(cat, texte):
    assert generique(cat, texte)


@pytest.mark.parametrize("cat,texte", [
    ("telephone", "555-1234"), ("telephone", "06 12 34 56 78"), ("telephone", "5, 5, 5, 1, 2, 3, 4"),
    ("telephone", "zéro six douze trente-quatre"), ("telephone", "2-24-somebody"), ("telephone", "59-59"),
    ("age", "14"), ("age", "12-year-old"), ("age", "seven-year-old"), ("age", "mid-30s"), ("age", "11 years old"),
    ("adresse", "emerald street"), ("adresse", "59 alderwood drive"), ("adresse", "room 108"), ("adresse", "10-4"),
    ("adresse", "stafford, california"), ("adresse", "alderwood, a-l-d-e-r-w-o-o-d"), ("adresse", "3201"),
    ("maladie", "bipolar"), ("maladie", "seizure"), ("maladie", "heart attack"), ("maladie", "psychiatric problems"),
    ("sensible", "black"), ("sensible", "white male"), ("sensible", "dark-skinned"), ("sensible", "light-skinned"),
    ("sensible", "white"), ("sensible", "black shirt guy"),
    ("identifiant", "123456789"), ("date", "august 11, 1959"), ("plaque", "california"), ("courriel", "jean@x.fr"),
])
def test_valeur_ou_doute_reste_detectee(cat, texte):
    assert not generique(cat, texte)


def test_comptage_exige_une_suite_assez_longue():
    assert en_comptage("1, 2, 3, 4, 5")
    assert not en_comptage("1, 2, 3, 4")                         # moins de cinq termes
    assert not en_comptage("5, 5, 5, 1, 2, 3, 4")                # numéro, la suite ne porte pas 60 % des nombres
    assert not en_comptage("someone often network")              # « one », « ten », « two » dans d'autres mots


@pytest.mark.parametrize("texte,attendu", [
    ("male", False), ("female officer", False), ("male subject", False), ("supervisor", False), ("one adult", False),
    ("patient", False), ("shooter", False), ("paramedics", False), ("you hear me", False), ("i need someone", False),
    ("honey", False), ("young lady", False), ("little girl", False), ("no one", False), ("somebody else", False),
    ("la dame", False), ("le monsieur", False), ("la dame Martin", True),
    ("sapeurs-pompiers", False), ("Les sapeurs-pompiers", False), ("Votre numéro", False), ("le sapeur Dupont", True),
    ("white guy", True), ("black person", True), ("Larry", True), ("cable man", True), ("Sylvia Klebingedis", True),
    ("Kirby Nichol", True), ("little sister Kathy", True),
])
def test_personne_generique_etendue(texte, attendu):
    assert nominatif(texte) is attendu


def test_detecteur_filtre_les_generiques_et_garde_les_valeurs():
    class FauxGliner:
        def predire(self, texte, etiquettes, seuil):
            return [Empan(0, 5, "phone number", 0.9, "phone"), Empan(6, 12, "street address", 0.9, "address"),
                    Empan(13, 29, "street address", 0.9, "4850 emerald street")]

    d = object.__new__(Detecteur)
    d.categories, d.regles, d.xlmr, d.gliner = set(DEFAUT), False, None, FauxGliner()
    d.seuil_gliner, d.seuils_categorie = 0.3, SEUILS_GLINER_CATEGORIE
    d.labels = etiquettes_gliner(d.categories)
    sortie = d.detecter("phone address 4850 emerald street")
    assert [(e.categorie, e.texte) for e in sortie] == [("adresse", "4850 emerald street")]


def test_version_de_decision_incrementee():
    assert VERSION_DECISION >= 6                                # la logique a changé : les cibles anciennes se re-décident
