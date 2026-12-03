"""Règles déterministes multilingues, en complément des détecteurs neuronaux : elles rattrapent ce que l'ASR rend sous
une forme que les modèles d'entités voient mal (numéros dictés en toutes lettres, adresses à numéro, âges).

Politique : dans le doute, détecter. Une fausse alerte coûte un tronçon écarté ; une fuite coûte une donnée
identifiante sortie du producteur. Les motifs sont volontairement larges.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Detection:
    categorie: str
    start: int
    end: int
    texte: str
    source: str = "regles"
    score: float = 1.0
    label: str = ""


NOMBRES = {
    "fr": "zéro zero un une deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize vingt "
          "trente quarante cinquante soixante cent cents mille",
    "en": "zero oh one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
          "seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand double triple",
    "de": "null eins zwei zwo drei vier fünf sechs sieben acht neun zehn elf zwölf zwanzig dreißig vierzig fünfzig "
          "sechzig siebzig achtzig neunzig hundert tausend",
    "es": "cero uno una dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince veinte treinta "
          "cuarenta cincuenta sesenta setenta ochenta noventa cien ciento mil",
    "it": "zero uno due tre quattro cinque sei sette otto nove dieci undici dodici venti trenta quaranta cinquanta "
          "sessanta settanta ottanta novanta cento mille",
    "pt": "zero um uma dois duas três quatro cinco seis meia sete oito nove dez onze doze treze catorze quatorze quinze "
          "dezasseis dezesseis vinte trinta quarenta cinquenta sessenta setenta oitenta noventa cem cento mil",
    "pl": "zero jeden jedna dwa dwie trzy cztery pięć sześć siedem osiem dziewięć dziesięć dwadzieścia trzydzieści "
          "czterdzieści pięćdziesiąt sto tysiąc",
    "ru": "ноль один одна два две три четыре пять шесть семь восемь девять десять двадцать тридцать сорок пятьдесят "
          "шестьдесят семьдесят восемьдесят девяносто сто тысяча",
    "ar": "صفر واحد اثنان اثنين ثلاثة أربعة خمسة ستة سبعة ثمانية تسعة عشرة",
}
_TOUS_NOMBRES = sorted({m for v in NOMBRES.values() for m in v.split()}, key=len, reverse=True)
_NB = r"(?:\d+|" + "|".join(re.escape(m) for m in _TOUS_NOMBRES) + r")(?:-(?:\w+))*"
# cinq nombres ou groupes de chiffres consécutifs (avec liaisons « et », tirets, virgules) : un numéro dicté
NUMERO_DICTE = re.compile(rf"(?<!\w)(?:{_NB})(?:[\s,.\-]+(?:et\s+|and\s+|und\s+|y\s+|e\s+|i\s+|и\s+)?(?:{_NB})){{4,}}(?!\w)",
                          re.IGNORECASE)
CHIFFRES = re.compile(r"(?<!\w)\+?\d(?:[\s.\-/]?\d){7,}(?!\w)")
COURRIEL = re.compile(r"[\w.+\-]+@[\w\-]+\.[\w.\-]+|\b\w+\s+(?:arobase|arroba|at|chez)\s+\w+\s+(?:point|dot|ponto|punto)\s+\w+\b",
                      re.IGNORECASE)
PLAQUE_FR = re.compile(r"(?<!\w)[A-Z]{2}[\s\-]?\d{3}[\s\-]?[A-Z]{2}(?!\w)|(?<!\w)\d{1,4}[\s\-]?[A-Z]{2,3}[\s\-]?\d{2}(?!\w)"
                      r"|(?<!\w)(?:[A-Z]{2}[\s\-]\d{2}[\s\-](?:\d{2}|[A-Z]{2})|\d{2}[\s\-][A-Z]{2}[\s\-]\d{2})(?!\w)")   # Portugal
DATE = re.compile(r"(?<!\w)\d{1,2}[/.\-]\d{1,2}[/.\-](?:19|20)?\d{2}(?!\w)")
NE_LE = re.compile(r"\b(?:né|née|nés|born(?: on)?|geboren(?: am)?|nacid[oa]|nat[oa] il|nascid[oa]|nasceu|urodzon[ay]|родил(?:ся|ась))\b",
                   re.IGNORECASE)
VOIES = {
    "fr": r"rue|avenue|av\.|boulevard|bd|chemin|route|impasse|allée|place|quai|cours|lotissement|lieu-dit|résidence|square|"
          r"faubourg|hameau|passage|sentier|rond-point|cité",
    "en": r"street|st\.|avenue|ave\.?|road|rd\.?|drive|lane|boulevard|blvd|court|way|place|highway|hwy|parkway|terrace",
    "de": r"straße|strasse|str\.|weg|platz|gasse|allee|ring|damm|ufer",
    "es": r"calle|avenida|avda\.|plaza|paseo|carretera|camino|ronda",
    "it": r"via|viale|piazza|corso|vicolo|largo|strada",
    "pt": r"rua|travessa|praça|praceta|estrada|alameda|beco|largo|rotunda|bairro|urbanização",
    "pl": r"ulica|ul\.|aleja|al\.|plac|osiedle|os\.",
    "ru": r"улица|ул\.|проспект|пр-т|переулок|пер\.|площадь|шоссе|дом",
    "ar": r"شارع|حي|طريق",
}
_VOIE = "|".join(VOIES.values())
# types de voie qui sont aussi des mots courants (« sur place », « au cours de », « on the way », « en route ») :
# ils ne comptent que suivis d'un numéro ou d'un nom à majuscule, jamais d'un simple article
AMBIGUS = {"place", "cours", "route", "way", "court", "via", "al\\.", "os\\.", "дом", "passage", "ring", "largo",
           "strada", "plaza", "estrada", "largo", "camino", "ronda", "terrace", "lane", "drive", "st\\.", "rd\\.?", "ave\\.?", "av\\.",
           "bd", "cité", "square", "weg", "damm", "ufer", "corso", "حي", "طريق"}
_VOIE_SURE = "|".join(v for v in "|".join(VOIES.values()).split("|") if v not in AMBIGUS)
_ARTICLES = r"de\s+la|da|das|dos|do|du|des|de|d'|la|le|l'|of\s+the|von\s+der|von|der|di|del|della|de\s+los|de\s+las"
ADRESSES = [
    re.compile(rf"(?<!\w)\d{{1,4}}\s*(?:bis|ter|[a-d])?\s*,?\s+(?:{_VOIE})(?!\w)", re.IGNORECASE),        # 12 rue …
    re.compile(rf"(?<!\w)(?:{_VOIE_SURE})\s+(?:{_ARTICLES})\s*[\w'\-]+", re.IGNORECASE),                  # rue de la Paix
    re.compile(rf"(?<!\w)(?i:{_VOIE})\s+[A-ZÀ-ÝА-Я][\w'\-]+"),                                         # place Bellecour
    re.compile(r"(?<!\w)\w+(?:straße|strasse|weg|gasse)\s+\d{1,4}(?!\w)", re.IGNORECASE),               # Hauptstraße 5
    re.compile(r"(?<!\w)\d{1,4}\s+\w+\s+(?:street|road|avenue|drive|lane|boulevard|court|way)(?!\w)", re.IGNORECASE),
    re.compile(r"(?<!\w)[A-Z][a-z]+\s+(?:Street|Road|Avenue|Drive|Lane|Boulevard|Court)(?!\w)"),           # Elm Street
]
CODE_POSTAL = re.compile(r"(?<!\w)(?:\d{4}-\d{3}|\d{5}|\d{2}\s\d{3})(?!\w)")
_NB_SIMPLE = r"(?:\d{1,3}|" + "|".join(re.escape(m) for m in _TOUS_NOMBRES if m not in ("oh", "double", "triple")) + r")"
AGE = re.compile(
    rf"(?<!\w){_NB_SIMPLE}(?:[\s\-]{_NB_SIMPLE})*\s+ans\b"
    r"|\bâgée?\s+de\b|\b\d{1,3}[\s\-]years?[\s\-]old\b|\byears?\s+old\b|\baged\s+\d{1,3}\b"
    rf"|(?<!\w){_NB_SIMPLE}(?:\s+(?:e|y)\s+{_NB_SIMPLE})*\s+(?:anos|años)\b"     # « oitenta e dois anos »
    rf"|(?<!\w){_NB_SIMPLE}\s+jahre\s+alt\b|(?<!\w)\d{{1,3}}\s+(?:años|anos|anni|lat|лет|года|год)\b",
    re.IGNORECASE)

REGLES: list[tuple[str, re.Pattern]] = [
    ("telephone", NUMERO_DICTE), ("telephone", CHIFFRES), ("courriel", COURRIEL), ("plaque", PLAQUE_FR),
    ("date", DATE), ("date", NE_LE), *[("adresse", a) for a in ADRESSES], ("adresse", CODE_POSTAL), ("age", AGE),
]


def detecter(texte: str, categories: set[str] | None = None) -> list[Detection]:
    out = []
    for cat, motif in REGLES:
        if categories is not None and cat not in categories:
            continue
        for m in motif.finditer(texte):
            out.append(Detection(cat, m.start(), m.end(), m.group(), label=f"regle:{cat}"))
    return out
