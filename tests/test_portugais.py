"""Portugais (décision de CG du 2026-12-03) : langue proposée et règles déterministes propres."""
import pytest

from tronconneur import langues, regles


def test_portugais_propose_par_defaut():
    assert langues.libelle("pt") == "portugais" and "pt" in langues.DEFAUT
    assert langues.valider(["pt", "es"]) == ["pt", "es"]


@pytest.mark.parametrize("categorie,texte", [
    ("adresse", "moro na rua das Flores"),
    ("adresse", "é no número 12 travessa do Carmo"),
    ("adresse", "praça da República em Bragança"),
    ("adresse", "o código é 5300-253"),
    ("age", "o meu pai tem oitenta anos"),
    ("age", "uma criança de 4 anos"),
    ("telephone", "nove um dois três quatro cinco seis sete oito"),
    ("telephone", "o meu número é 912 345 678"),
    ("date", "nascida em Maio"),
    ("plaque", "a matrícula é AB-12-CD"),
    ("courriel", "joao arroba exemplo ponto pt"),
])
def test_regles_portugaises(categorie, texte):
    assert categorie in {d.categorie for d in regles.detecter(texte)}


@pytest.mark.parametrize("texte", ["o senhor está a respirar", "sim, pode vir depressa", "há muito fumo na cozinha"])
def test_phrases_sans_identifiant(texte):
    assert regles.detecter(texte) == []
