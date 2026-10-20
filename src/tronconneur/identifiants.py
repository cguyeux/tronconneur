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
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from . import regles
from .gliner_onnx import GlinerOnnx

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
# 5 = tronçon sans parole écarté (probabilité de parole maximale de Silero sous SEUIL_PAROLE, 2026-10-20, P1.4).
VERSION_DECISION = 5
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
je moi me mon ma mes tu toi te ton ta tes il lui le la les elle eux elles nous vous on son sa ses leur leurs notre nos
votre vos quelqu'un personne gens homme femme monsieur madame mademoiselle messieurs dames enfant enfants bébé gamin
gamine maman papa mère père frère sœur soeur fils fille mari épouse copain copine ami amie voisin voisine grand-mère
grand-père oncle tante cousin cousine docteur médecin pompier pompiers opérateur un une des du de l' ce cette ces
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
    def __init__(self, detecteurs: list[str], categories: list[str], dossiers: dict[str, Path], *,
                 seuil_gliner: float = 0.3, seuil_xlmr: float = 0.5, threads: int = 0, providers=None,
                 seuils_categorie: dict[str, float] | None = None):
        self.categories = set(categories)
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
        return sorted(out, key=lambda d: (d.start, d.end))


def decider(asr: dict, entites: list[regles.Detection], *, seuil_confiance: float = 0.55,
            parole_max: float | None = None, seuil_parole: float = SEUIL_PAROLE) -> Verdict:
    """`parole_max` : probabilité de parole maximale du tronçon (Silero), `None` si elle n'a pas été mesurée (le filtre
    n'agit alors pas : une mesure absente ne prouve pas l'absence de parole)."""
    motifs = []
    if asr.get("hallucination"):
        motifs.append(f"transcription:{asr['hallucination']}")
    if parole_max is not None and parole_max < seuil_parole:
        motifs.append("transcription:sans_parole")
    if asr.get("confiance", 0.0) < seuil_confiance:
        motifs.append("confiance_asr_basse")
    cats = sorted({e.categorie for e in entites})
    motifs += [f"entite:{c}" for c in cats]
    return Verdict("non_anonymise" if motifs else "anonymise", motifs, [asdict(e) for e in entites])
