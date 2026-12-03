"""Détection d'identifiants dans le transcrit d'un tronçon et décision anonymisé / non anonymisé.

Catégories cochables dans l'interface ; chaque détecteur y rattache ses propres étiquettes. Par défaut, « commune » est
décochée : en secours à personne, presque chaque tronçon nomme une commune, et l'écarter viderait le corpus (le banc
IAppels a mesuré 100 % de sur-masquage des communes par GLiNER, P9.4). « maladie » est cochée depuis la décision 4
(2026-10-18, décision de CG après l'audit de fuite P1.4 : un diagnostic comme « Bipolar » passait au seuil 0,3 ; coût mesuré
sur la cible 911, quelques pour cent de tronçons retenus en moins). Les priorités de la visio du 2026-10-14 (adresses,
âges, noms) sont cochées.

Décision prudente : un tronçon n'est « anonymisé » que si aucun détecteur n'y trouve une entité d'une catégorie active,
que la confiance moyenne de l'ASR atteint le seuil, et que le transcrit n'est ni vide ni halluciné. Un transcrit vide ou
douteux ne prouve pas l'absence d'identifiant dans l'audio : il part en « non anonymisé ».
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from . import regles
from .gliner_onnx import GlinerOnnx
from .termes import Termes

CATEGORIES = {
    "personne": "noms et prénoms",
    "adresse": "adresses, codes postaux, lieux précis",
    "telephone": "numéros de téléphone, y compris dictés",
    "courriel": "adresses électroniques",
    "identifiant": "numéros d'identité, de sécurité sociale, de compte",
    "plaque": "immatriculations",
    "date": "dates de naissance",
    "age": "âges",
    "sensible": "origine, religion, opinions, orientation (art. 9 RGPD)",
    "commune": "noms de communes et de villes",
    "maladie": "pathologies et données de santé",
}
# Catégories que l'utilisateur ne peut pas décocher (P1.33) : un âge ou une date de naissance identifie dans un petit
# village ; mesuré sur le lot SDIS 01, les décocher laisse passer 3 porteurs de plus parmi 162 retenus. Ajoutées d'office
# à `Config.categories`, cochées et grisées dans la page de lancement. `sensible` et `maladie` restent un choix du site.
CATEGORIES_OBLIGATOIRES = ("age", "date")
DEFAUT = ["personne", "adresse", "telephone", "courriel", "identifiant", "plaque", "date", "age", "sensible", "maladie"]
# Seuil GLiNER propre à certaines catégories, plus bas que le seuil général : l'audit de fuite P1.4 (2026-10-16) a trouvé
# des dates, des diagnostics et des noms de rue sous 0,3 ; abaissé à 0,15 pour date, sensible et adresse (3 fuites nettes
# sur 4 rattrapées, 15 tronçons propres de plus écartés sur 241).
SEUILS_GLINER_CATEGORIE = {"date": 0.15, "sensible": 0.15, "adresse": 0.15}

# Version de la LOGIQUE de décision (règles, filtres, seuils par défaut). À incrémenter à chaque changement qui peut
# modifier un verdict : elle entre dans l'empreinte de décision d'une cible, si bien qu'une cible traitée par une
# version antérieure voit ses décisions recalculées (sans retranscription) à la relance, au lieu de garder en cache des
# verdicts rendus par un code qui n'existe plus. 2 = filtre des empans « personne » non nominatifs (2026-10-14) ;
# 3 = ordre canonique des étiquettes GLiNER dans le prompt (2026-10-16, P1.13) ;
# 4 = « maladie » cochée par défaut et seuil GLiNER 0,15 pour date, sensible, adresse (2026-10-18, P1.4) ;
# 5 = tronçon sans parole écarté (probabilité de parole maximale de Silero sous SEUIL_PAROLE, 2026-10-20, P1.4) ;
# 6 = empans génériques ignorés (« phone », « address », comptage, « how old »…, 2026-11-18, P1.21) ;
# 7 = tronçon plus court que DUREE_MIN_S écarté de l'écoute (décision de CG du 2026-12-02, P1.39).
VERSION_DECISION = 7
# Durée minimale (s) d'un tronçon retenu pour l'écoute. Mesuré le 2026-11-27 (P1.39, 911 et SDIS 01, un écouteur) : 3 s retire
# 16 à 20 % des tronçons pour 4 à 6 % de la durée, et aucune des 9 fuites entendues au SDIS 01 ne se trouve sous 3 s.
# 0 = filtre coupé.
DUREE_MIN_S = 3.0
# Probabilité de parole MAXIMALE (Silero v6, 16 kHz) sous laquelle un tronçon est dit sans parole. Whisper y invente une
# formule (« Thank you », « Merci », « We'll be right back ») que ni `no_speech_prob` ni le niveau sonore ne trahissent.
# Mesuré sur la cible 911 (427 tronçons) : les 11 « Thank you » retenus ont un maximum de 0,03 à 0,30, tous les autres
# tronçons courts retenus 0,71 ou plus ; un seul tronçon entre 0,35 et 0,5 (7_5, 0,45, parole plausible). 0,40 (CG,
# 2026-10-20) centre l'intervalle libre entre le dernier tronçon sans parole (0,37) et la première vraie parole (0,45) :
# à 0,35 le « Thank you » 14_17 n'était qu'à 0,003 du seuil (0,347), instable d'une machine à l'autre.
SEUIL_PAROLE = 0.40

GLINER_LABELS = {
    "personne": ["person"], "adresse": ["street address"], "telephone": ["phone number"], "courriel": ["email"],
    "identifiant": ["social security number", "identity card number"], "plaque": ["license plate number"],
    "date": ["date of birth"], "age": ["age"], "sensible": ["religion", "ethnic origin"],
    "commune": ["city"], "maladie": ["medical condition"],
}
XLMR_LABELS = {
    "PERSON_NAME": "personne", "PERSON_ALIAS": "personne", "PROPER_NAME": "personne", "PERSON_IDENTIFIER": "identifiant",
    "ACCOUNT_IDENTIFIER": "identifiant", "BANK_ACCOUNT_IDENTIFIER": "identifiant", "DOCUMENT_IDENTIFIER": "identifiant",
    "PAYMENT_CARD": "identifiant", "PAYMENT_CARD_SECURITY": "identifiant", "DEVICE_IDENTIFIER": "identifiant",
    "IP_ADDRESS": "identifiant", "AUTH_SECRET": "identifiant", "POSTAL_ADDRESS": "adresse", "GEO_LOCATION": "adresse",
    "LOCATION": "commune", "PHONE_NUMBER": "telephone", "CONTACT_HANDLE": "telephone", "EMAIL_ADDRESS": "courriel",
    "IDENTIFYING_LINK": "courriel", "VEHICLE_IDENTIFIER": "plaque", "DATE_OF_BIRTH": "date", "PERSON_ATTRIBUTE": "age",
    "HEALTH_DATA": "maladie", "BIOMETRIC_DATA": "maladie", "ETHNIC_ORIGIN": "sensible", "POLITICAL_OPINION": "sensible",
    "RELIGION_OR_BELIEF": "sensible", "SEXUAL_ORIENTATION": "sensible", "TRADE_UNION_MEMBERSHIP": "sensible",
    "CRIMINAL_OFFENCE_DATA": "sensible",
}


# Mots qui ne désignent personne en particulier. GLiNER (étiquette « person ») les marque massivement sur de l'oral :
# sur 20 appels 911, 842 détections « personne » dont « I » 214, « you » 115, « he » 105, « sir » 37 (2026-10-14).
# Une entité « personne » faite uniquement de ces mots (déterminants compris) est ignorée ; un vrai nom n'y figure pas.
NON_NOMINATIFS = set("""
i me my mine myself you your yours yourself he him his himself she her hers herself it its we us our ours they them
their theirs someone somebody anyone anybody everyone everybody nobody one ones people person persons man men woman women
guy guys girl girls boy boys kid kids child children baby babies sir ma'am maam madam mister miss mrs mr ms officer
officers deputy sheriff doctor nurse dispatcher operator lady gentleman mom mommy mum mother dad daddy father parents
brother sister son daughter husband wife boyfriend girlfriend friend friends neighbor neighbour neighbors grandma grandpa
grandmother grandfather uncle aunt cousin family baby's the a an this that these those
male female subject subjects supervisor adult adults patient patients shooter suspect victim paramedic paramedics sergeant
caller name names okay ok honey sweetie dear buddy bro young little lady hear need else no
je moi me mon ma mes tu toi te ton ta tes il lui le la les elle eux elles nous vous on son sa ses leur leurs notre nos
votre vos quelqu'un personne gens homme femme monsieur madame mademoiselle messieurs dames dame demoiselle gars mec jeune
enfant enfants bébé gamin
gamine maman papa mère père frère sœur soeur fils fille mari épouse copain copine ami amie voisin voisine grand-mère
grand-père oncle tante cousin cousine docteur médecin pompier pompiers sapeur sapeurs sapeur-pompier sapeurs-pompiers
numéro numéros opérateur un une des du de l' ce cette ces
ich mich mir du dich dir er ihn ihm sie ihr wir uns jemand mann frau herr kind mutter vater bruder schwester
yo me mí tú te él ella nosotros ellos ellas alguien señor señora hombre mujer niño madre padre hermano hermana
io mi tu ti lui lei noi voi loro qualcuno signore signora uomo donna bambino madre padre fratello sorella
ja mnie ty ciebie on ona my wy oni ktoś pan pani mężczyzna kobieta dziecko matka ojciec brat siostra
я меня мне ты тебя он его она её мы вы они кто-то мужчина женщина ребёнок мать отец брат сестра
""".split())


def nominatif(texte: str) -> bool:
    """Vrai si l'empan contient au moins un mot qui n'est ni pronom, ni titre, ni nom commun de personne."""
    import re as _re
    mots_ = [m for m in _re.findall(r"[\w'’-]+", texte.casefold().replace("’", "'")) if m]
    return any(m not in NON_NOMINATIFS for m in mots_)


# ---------- empans génériques (P1.21) ----------
# Un détecteur marque souvent un MOT DE LA CATÉGORIE et non une valeur : « phone » (téléphone), « address » (adresse),
# « front of the house » (adresse), « how old » (âge), « wound » (maladie), un comptage de massage cardiaque « 1, 2, 3, 4,
# 5, 6 » (téléphone, âge). Sur la cible 911 du profil cpu, 83 des 189 tronçons écartés pour entité ne portaient que de
# tels empans (P1.19, 2026-11-17). Règle, comme pour « personne » : un empan fait UNIQUEMENT de mots de son lexique est
# ignoré ; un seul mot hors lexique (un nom de rue, un chiffre, une couleur de peau) le garde. Les lexiques sont courts et
# nomment des choses, jamais des valeurs : ce qui n'y figure pas reste détecté (dans le doute, détecter). Anglais et
# français seulement (corpus 911 et SDIS 01) ; une autre langue garde le comportement antérieur.
_LIEU = """address addresses street streets road roads avenue drive lane house houses home apartment apt building
complex floor level room rooms front back side left right door entrance exit corner intersection area place location
upstairs downstairs outside inside first second third fourth next
what's what where which city state county town zip code are is you your in the a an of my it here there at on to
adresse rue rues route routes avenue chemin impasse maison domicile appartement immeuble bâtiment étage rez-de-chaussée
devant derrière côté gauche droite porte entrée sortie coin carrefour intersection ville quartier endroit lieu
premier première deuxième troisième quelle quel quelle est vous êtes où ici là la le les l' du des de un une mon ma
votre notre chez à au en d'""".split()
_TELEPHONE = """phone phones number numbers telephone cell cellphone mobile landline line contact call calls
non-emergency emergency my your the a an of this that
téléphone téléphones portable portables numéro numéros appel fixe mon ma votre le la de du""".split()
_AGE = """how old age ages are is you he she it year years old adult adults child children kid kids baby babies minor minors
teen teens teenager teenagers young younger older elderly people persons men women guys boys girls the a an of
quel quelle âge âges ans adulte adultes enfant enfants bébé bébés mineur mineurs ado adolescent adolescents personnes
le la les un une des du de est vous il elle""".split()
_MALADIE = """wound wounds injured injury injuries hurt bleeding blood pain painful severely badly right on the a an my his her
blessé blessée blessure blessures saigne saigne saignement douleur gravement mal sur la le les un une de du""".split()
# Couleur + vêtement ou véhicule (« white shirt and white pants ») n'est pas une origine ; une couleur seule, ou suivie de
# « guy », « man », « person », « skin », reste détectée (art. 9 RGPD).
_COULEURS = set("""white black red blue green yellow gray grey brown dark light orange purple pink tan navy blanc blanche
noir noire rouge bleu bleue vert verte jaune gris grise marron foncé foncée clair claire""".split())
_OBJETS = set("""shirt t-shirt tee pants jeans shorts jacket coat hoodie sweatshirt sweater dress skirt hat cap shoes sneakers
boots vest car truck van suv vehicle bike motorcycle bag backpack tshirt chemise pantalon veste manteau robe jupe casquette
chaussures voiture camion camionnette moto sac""".split())
_LIENS = set("and et with avec a an the".split())
_INTERJECTIONS = {"my god", "oh my god", "oh god", "god", "oh my gosh", "mon dieu", "oh mon dieu", "dieu"}
_URGENCE = {"911", "9 1 1", "9-1-1", "nine one one", "112", "999"}   # numéros d'appel d'urgence, pas ceux d'une personne
# Mots de conversation qui ne désignent rien : un empan qui n'en contient pas d'autre est ignoré, quelle que soit la catégorie.
_DISCOURS = set("""hello hi hey okay ok yes yeah yep no nope oh uh um like it's that's thank thanks please sorry well right
bonjour salut allô oui non merci d'accord voilà bon ben""".split())
_PERSONNES = set("""kid kids child children adult adults person persons people man men woman women guy guys boy boys girl girls
baby babies minor minors enfant enfants adulte adultes personne personnes""".split())
GENERIQUES = {"adresse": set(_LIEU), "telephone": set(_TELEPHONE), "age": set(_AGE), "maladie": set(_MALADIE)}

_NOMS_NOMBRES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
                 "seventeen eighteen nineteen twenty thirty forty fifty sixty").split()
_VAL_NOMBRE = {m: i for i, m in enumerate(_NOMS_NOMBRES[:21])} | {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}
_VAL_NOMBRE |= {m: i for i, m in enumerate("zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze "
                                           "quinze seize vingt".split()) if i < 21} | {"une": 1}
_JETON_NOMBRE = re.compile(r"\b(?:\d+|" + "|".join(sorted(map(re.escape, _VAL_NOMBRE), key=len, reverse=True)) + r")\b", re.I)
SUITE_MIN = 5        # nombre minimal de termes d'une suite de comptage (massage cardiaque : « 1, 2, 3, 4, 5, 6… »)


def _mots(texte: str) -> list[str]:
    return [m for m in re.findall(r"[\w'’-]+", texte.casefold().replace("’", "'")) if m]


def en_comptage(texte: str) -> bool:
    """Vrai si une suite croissante d'au moins SUITE_MIN nombres de pas 1 (de 2 si l'ASR en a oublié un, jamais plus de
    30 % de pas de 2) porte plus de 60 % des nombres de l'empan : un comptage (massage cardiaque, ventilation), pas un
    numéro. Un numéro de téléphone dicté ne monte pas de un en un sur cinq termes."""
    vals = [int(m.group(0)) if m.group(0).isdigit() else _VAL_NOMBRE[m.group(0).casefold()]
            for m in _JETON_NOMBRE.finditer(texte)]
    if len(vals) < SUITE_MIN:
        return False
    chaines, debut = [], 0
    for i in range(1, len(vals) + 1):
        if i == len(vals) or vals[i] - vals[i - 1] not in (1, 2):
            pas = [vals[j + 1] - vals[j] for j in range(debut, i - 1)]
            chaines.append((i - debut, pas.count(1), len(pas)))
            debut = i
    return any(n >= SUITE_MIN and p1 >= 0.7 * np_ and n > 0.6 * len(vals) for n, p1, np_ in chaines)


def generique(categorie: str, texte: str) -> bool:
    """Vrai si l'empan, rangé par un détecteur sous `categorie`, ne désigne aucune valeur identifiante (P1.21)."""
    mots = _mots(texte)
    if not mots:
        return True
    plat = " ".join(mots)
    if plat in _URGENCE or all(m in _DISCOURS for m in mots):
        return True
    if categorie == "sensible":
        if plat in _INTERJECTIONS:
            return True
        return (all(m in _COULEURS | _OBJETS | _LIENS for m in mots) and any(m in _OBJETS for m in mots)
                and any(m in _COULEURS for m in mots))
    if categorie in ("telephone", "age", "identifiant") and en_comptage(texte):
        return True
    lexique = GENERIQUES.get(categorie)
    if lexique is None:
        return False
    if categorie == "age" and mots[-1] in _PERSONNES and all(
            m in lexique or m in _VAL_NOMBRE or m.isdigit() for m in mots):
        return True                       # « six kids », « one adult » : un effectif, pas un âge
    return all(m in lexique for m in mots)


def filtrer_generiques(entites: list[regles.Detection]) -> list[regles.Detection]:
    return [e for e in entites if not generique(e.categorie, e.texte)]


class TokenClsOnnx:
    """Classification de jetons (BIO) sur ONNX Runtime : modèle XLM-R `bardsai/eu-pii-anonimization-multilang`."""

    def __init__(self, dossier: Path, threads: int = 0, providers: list[str] | None = None):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        dossier = Path(dossier)
        cfg = json.loads((dossier / "config.json").read_text(encoding="utf-8"))
        self.id2label = {int(k): v for k, v in cfg["id2label"].items()}
        self.tok = Tokenizer.from_file(str(dossier / "tokenizer.json"))
        self.tok.enable_truncation(max_length=512)
        self.tok.no_padding()
        opts = ort.SessionOptions()
        if threads:
            opts.intra_op_num_threads = threads
        onnx = sorted(dossier.glob("*.onnx"))[0]
        self.sess = ort.InferenceSession(str(onnx), sess_options=opts, providers=providers or ["CPUExecutionProvider"])
        self.entrees = {i.name for i in self.sess.get_inputs()}

    def predire(self, texte: str, seuil: float = 0.5) -> list[tuple[str, int, int, float]]:
        enc = self.tok.encode(texte)
        d = {"input_ids": np.array([enc.ids], np.int64), "attention_mask": np.array([enc.attention_mask], np.int64)}
        if "token_type_ids" in self.entrees:
            d["token_type_ids"] = np.zeros_like(d["input_ids"])
        logits = self.sess.run(None, {k: v for k, v in d.items() if k in self.entrees})[0][0]
        p = np.exp(logits - logits.max(-1, keepdims=True))
        p /= p.sum(-1, keepdims=True)
        out: list[list] = []
        for (s, e), lab_id, prob in zip(enc.offsets, p.argmax(-1), p.max(-1)):
            if s == e:
                continue
            lab = self.id2label[int(lab_id)]
            if lab == "O" or prob < seuil:
                continue
            typ = lab[2:]
            if out and out[-1][0] == typ and (lab.startswith("I-") or s <= out[-1][2] + 1):
                out[-1][2] = e
                out[-1][3] = max(out[-1][3], float(prob))
            else:
                out.append([typ, s, e, float(prob)])
        return [tuple(o) for o in out]


@dataclass
class Verdict:
    statut: str                   # "anonymise" | "non_anonymise"
    motifs: list[str]
    entites: list[dict]

    def dict(self) -> dict:
        return asdict(self)


def etiquettes_gliner(categories) -> dict[str, str]:
    """Étiquette GLiNER -> catégorie, dans l'ordre CANONIQUE de CATEGORIES (jamais celui d'un `set`)."""
    return {lab: cat for cat in CATEGORIES if cat in categories for lab in GLINER_LABELS[cat]}


class Detecteur:
    termes: Termes | None = None

    def __init__(self, detecteurs: list[str], categories: list[str], dossiers: dict[str, Path], *,
                 seuil_gliner: float = 0.3, seuil_xlmr: float = 0.5, threads: int = 0, providers=None,
                 seuils_categorie: dict[str, float] | None = None, termes: Termes | None = None):
        self.categories = set(categories)
        self.termes = termes                      # liste de termes à bannir du site (P1.38), indépendante des catégories
        self.gliner = self.xlmr = None
        self.regles = "regles" in detecteurs
        self.seuil_gliner, self.seuil_xlmr = seuil_gliner, seuil_xlmr
        self.seuils_categorie = SEUILS_GLINER_CATEGORIE if seuils_categorie is None else seuils_categorie
        if "gliner" in detecteurs:
            self.gliner = GlinerOnnx(dossiers["gliner"], threads=threads, providers=providers)
            # Ordre CANONIQUE (celui de CATEGORIES) : le prompt de GLiNER range les étiquettes dans l'ordre donné et les
            # scores en dépendent (jusqu'à 0,07 mesuré) ; itérer sur le `set` des catégories suivait le hachage des
            # chaînes, donc PYTHONHASHSEED, et deux processus rendaient des scores différents sur un même texte (P1.13).
            self.labels = etiquettes_gliner(self.categories)
        if "xlmr" in detecteurs:
            self.xlmr = TokenClsOnnx(dossiers["xlmr"], threads=threads, providers=providers)

    def detecter(self, texte: str) -> list[regles.Detection]:
        out: list[regles.Detection] = []
        if not texte.strip():
            return out
        if self.regles:
            out += regles.detecter(texte, self.categories)
        if self.termes:
            out += self.termes.detecter(texte)
        if self.gliner and self.labels:
            bas = min([self.seuil_gliner] + [self.seuils_categorie.get(c, self.seuil_gliner) for c in self.labels.values()])
            for e in self.gliner.predire(texte, list(self.labels), bas):
                cat = self.labels[e.label]
                if e.score < self.seuils_categorie.get(cat, self.seuil_gliner):
                    continue
                if cat == "personne" and not nominatif(e.texte):
                    continue
                out.append(regles.Detection(self.labels[e.label], e.start, e.end, e.texte, "gliner", e.score, e.label))
        if self.xlmr:
            for typ, s, e, sc in self.xlmr.predire(texte, self.seuil_xlmr):
                cat = XLMR_LABELS.get(typ)
                if cat == "personne" and not nominatif(texte[s:e]):
                    continue
                if cat in self.categories:
                    out.append(regles.Detection(cat, s, e, texte[s:e], "xlmr", round(sc, 4), typ))
        return sorted(filtrer_generiques(out), key=lambda d: (d.start, d.end))


# Classes d'un tronçon ÉCARTÉ (P1.33, `résultats/p1_33/instruction.md`) : A aucune entité (motif ASR seul : confiance
# basse, hallucination, sans parole), B une seule entité de catégorie personne, B_autre une seule entité d'une autre
# catégorie, C une règle déclenchée (34 porteurs sur 34 mesurés), D plusieurs entités (environ un porteur sur deux).
# Seules A et B sont repêchables, sous double écoute (`sortie.CLASSES_REPECHABLES`, `sortie.appliquer_repechage`).


def classe_ecart(motifs: list[str], entites: list[dict]) -> str | None:
    """Classe d'écart d'un tronçon d'après son verdict ; `None` pour un tronçon retenu. `entites` : dicts du manifeste
    (déjà filtrés par les empans génériques et les « personne » non nominatifs)."""
    if not motifs:
        return None
    if any(e["source"] in ("regles", "termes") for e in entites):
        return "C"
    if not entites:
        return "A"
    if len(entites) > 1:
        return "D"
    return "B" if entites[0]["categorie"] == "personne" else "B_autre"


def decider(asr: dict, entites: list[regles.Detection], *, seuil_confiance: float = 0.55,
            parole_max: float | None = None, seuil_parole: float = SEUIL_PAROLE,
            duree_s: float | None = None, duree_min_s: float = DUREE_MIN_S) -> Verdict:
    """`parole_max` : probabilité de parole maximale du tronçon (Silero), `None` si elle n'a pas été mesurée (le filtre
    n'agit alors pas : une mesure absente ne prouve pas l'absence de parole)."""
    motifs = []
    if asr.get("hallucination"):
        motifs.append(f"transcription:{asr['hallucination']}")
    if parole_max is not None and parole_max < seuil_parole:
        motifs.append("transcription:sans_parole")
    if duree_s is not None and duree_s < duree_min_s:
        motifs.append("troncon_trop_court")
    if asr.get("confiance", 0.0) < seuil_confiance:
        motifs.append("confiance_asr_basse")
    cats = sorted({e.categorie for e in entites})
    motifs += [f"entite:{c}" for c in cats]
    return Verdict("non_anonymise" if motifs else "anonymise", motifs, [asdict(e) for e in entites])
