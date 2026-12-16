"""Serveur local de l'interface : bibliothèque standard seulement, lié à 127.0.0.1, protégé par un jeton.

Un fichier HTML ouvert seul ne peut ni lancer de modèles ni écrire dans un répertoire choisi ; ce serveur fait le lien
entre la page et le moteur. Protections : écoute sur la boucle locale uniquement, jeton aléatoire exigé sur toute route
d'API et d'audio (une page web tierce ouverte dans le même navigateur ne peut pas piloter l'outil), en-tête Host
contrôlé (rebond DNS), fichiers audio servis seulement depuis la cible du traitement.
"""
from __future__ import annotations

import json
import mimetypes
import os
import secrets
import string
import sys
import signal
import threading
import webbrowser
from dataclasses import fields
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__, catalogue, depot, langues
from .audio import EXTENSIONS
from .identifiants import CATEGORIES, CATEGORIES_OBLIGATOIRES, DEFAUT as CATEGORIES_DEFAUT
from .pipeline import Config, Etat, Pipeline
from .textes import Texte, de_exception, structure
from .sortie import (CLASSES_REPECHABLES, MOTIFS_INVALIDATION, appliquer_controle, appliquer_decision, appliquer_repechage,
                     lire_manifeste, poser_motif, relatif_troncon)

WEB = Path(__file__).resolve().parent / "web"


def _racine(nom: Texte, chemin: str) -> dict:
    """Point de départ au nom traduisible ; les autres portent le nom réel d'un dossier."""
    return {"nom": nom, "chemin": chemin, "i18n": structure(nom)}


def racines() -> list[dict]:
    """Points de départ du sélecteur de dossiers. `TRONCONNEUR_RACINES` (chemins séparés par `:`) les remplace tous :
    dans un conteneur, seul le volume de données a un sens."""
    fixes = os.environ.get("TRONCONNEUR_RACINES")
    if fixes:
        return [{"nom": p, "chemin": p} for p in fixes.split(os.pathsep) if os.path.isdir(p)]
    home = Path.home()
    out = [_racine(Texte("srv.racine.personnel", "Dossier personnel"), str(home))]
    for n in ("Bureau", "Desktop", "Documents", "Téléchargements", "Downloads"):
        if (home / n).is_dir():
            out.append({"nom": n, "chemin": str(home / n)})
    if sys.platform == "win32":
        for lettre in string.ascii_uppercase:
            if os.path.exists(f"{lettre}:\\"):
                out.append(_racine(Texte("srv.racine.lecteur", "Lecteur {lettre}:", lettre=lettre), f"{lettre}:\\"))
    elif sys.platform == "darwin":
        out.append({"nom": "Volumes", "chemin": "/Volumes"})
    else:
        for p in (f"/media/{os.environ.get('USER', '')}", "/mnt", "/"):
            if os.path.isdir(p):
                out.append({"nom": p, "chemin": p})
    return out


def lister_dossier(chemin: str) -> dict:
    p = Path(chemin).expanduser()
    if not p.is_dir():
        raise ValueError(Texte("srv.pas_un_repertoire", "pas un répertoire : {chemin}", chemin=p))
    dossiers, n_audio = [], 0
    try:
        for e in sorted(p.iterdir(), key=lambda e: e.name.casefold()):
            if e.name.startswith("."):
                continue
            try:
                if e.is_dir():
                    dossiers.append({"nom": e.name, "chemin": str(e)})
                elif e.suffix.lower() in EXTENSIONS:
                    n_audio += 1
            except OSError:
                continue
    except PermissionError:
        raise ValueError(Texte("srv.acces_refuse_chemin", "accès refusé : {chemin}", chemin=p))
    parent = str(p.parent) if p.parent != p else None
    return {"chemin": str(p.resolve()), "parent": parent, "dossiers": dossiers, "n_audio": n_audio,
            "existe_manifeste": (p / "manifeste.json").exists()}


class Application:
    def __init__(self, jeton: str | None = None, hotes: tuple[str, ...] = ()):
        self.jeton = jeton or secrets.token_urlsafe(18)
        self.hotes = hotes        # noms ou adresses sous lesquels le serveur est joint hors boucle locale ; « * » : tous
        self.etat = Etat()
        self.fil: threading.Thread | None = None
        self.derniere_cible: str | None = None

    def hote_autorise(self, h: str) -> bool:
        return "*" in self.hotes or h in self.hotes

    def catalogue(self) -> dict:
        gpu_ok, gpu_motif = catalogue.gpu_disponible()
        etapes, defauts = {}, {m: {} for m in catalogue.MODES}
        for e in catalogue.ETAPES:
            etapes[e] = {}
            for m in catalogue.MODES:
                opts = []
                for rang, o in enumerate(catalogue.options(e, m), start=1):
                    ok, motif = catalogue.option_disponible(o)
                    opts.append({"id": o.id, "libelle": o.libelle, "rang": rang, "dispo": ok, "motif": motif,
                                 "motif_i18n": structure(motif), "note": o.note})
                    if ok and e not in defauts[m]:
                        defauts[m][e] = o.id
                etapes[e][m] = opts
        profils = []
        for pr in catalogue.PROFILS:
            ok, motif = catalogue.profil_disponible(pr)
            profils.append({"id": pr.id, "libelle": pr.libelle, "materiel": pr.materiel, "note": pr.note,
                            "dispo": ok, "motif": motif, "motif_i18n": structure(motif), "reglages": pr.reglages()})
        return {"version": __version__, "plateforme": sys.platform,
                "profils": profils, "profil_conseille": catalogue.profil_conseille(), "materiel": catalogue.materiel(),
                "modes": {"portable": {"dispo": True, "motif": "processeur"}, "gpu": {"dispo": gpu_ok, "motif": gpu_motif, "motif_i18n": structure(gpu_motif)}},
                "etapes": etapes, "defauts": defauts, "langues": langues.LANGUES, "langues_defaut": langues.DEFAUT,
                "categories": CATEGORIES, "categories_defaut": CATEGORIES_DEFAUT,
                "categories_obligatoires": list(CATEGORIES_OBLIGATOIRES),
                # dossiers proposés d'office quand la page est vierge (conteneur : le volume de données)
                "dossiers_defaut": {"source": os.environ.get("TRONCONNEUR_SOURCE_DEFAUT", ""),
                                    "cible": os.environ.get("TRONCONNEUR_CIBLE_DEFAUT", "")},
                "depot": str(depot.dossier_depot() or ""), "extensions": sorted(EXTENSIONS),
                "reglages": depot.lire_reglages(),
                "en_cours": self.fil is not None and self.fil.is_alive(), "derniere_cible": self.derniere_cible}

    def lancer(self, d: dict) -> dict:
        if self.fil is not None and self.fil.is_alive():
            raise RuntimeError(Texte("srv.deja_en_cours", "un traitement est déjà en cours"))
        noms = {f.name for f in fields(Config)}
        if not isinstance(d.get("source"), str) or not isinstance(d.get("cible"), str):
            raise ValueError(Texte("srv.chemins_attendus", "source et cible : chemins attendus"))
        # la liste de termes du site est celle de l'administrateur : jamais un chemin envoyé par le navigateur (P1.38)
        cfg = Config(**{k: v for k, v in d.items() if k in noms and k != "fichier_termes"},
                     fichier_termes=depot.fichier_termes_actif())
        cfg.verifier()
        self.etat = Etat()
        self.etat.reinit(str(Path(cfg.cible).resolve()))
        self.derniere_cible = str(Path(cfg.cible).resolve())
        pipe = Pipeline(cfg, self.etat)

        def tourner():
            try:
                pipe.executer()
            except Exception:
                pass                                        # l'erreur est dans l'état et le journal

        self.fil = threading.Thread(target=tourner, daemon=True)
        self.fil.start()
        return {"ok": True, "cible": self.derniere_cible}

    def troncons(self, cible: str) -> dict:
        man = lire_manifeste(Path(cible))
        out = []
        # Échantillon d'écoute (P1.4) : un fichier `echantillon_ecoute.json` (liste de noms) à la racine de la cible restreint
        # la page de validation à ces tronçons, pour borner la fuite sur un tirage reproductible plutôt que sur tout le lot.
        f_ech = Path(cible) / "echantillon_ecoute.json"
        ech = set(json.loads(f_ech.read_text(encoding="utf-8"))) if f_ech.exists() else None
        for t in man["troncons"]:
            if ech is not None and t["nom"] not in ech:
                continue
            out.append({k: t.get(k) for k in ("nom", "x", "y", "langue", "langue_appel", "mixte", "debut", "fin",
                                               "texte", "confiance", "statut", "motifs", "validation", "locuteur",
                                               "motif_invalidation", "controle", "motif_controle", "classe_ecart", "repeche")}
                       | {"fichier": relatif_troncon(t),
                          "a_controler": ech is not None and t["statut"] != "anonymise",
                          "repechable": t["statut"] != "anonymise" and t.get("classe_ecart") in CLASSES_REPECHABLES,
                          "repechage": [{"auteur": x["auteur"], "decision": x["decision"]}
                                        for x in (t.get("repechage") or {}).values()],
                          "entites": [{"categorie": e["categorie"], "texte": e["texte"], "source": e["source"]}
                                      for e in t.get("entites", [])]})
        return {"cible": str(Path(cible).resolve()), "troncons": out, "config": man.get("config", {}),
                "langues": langues.LANGUES, "motifs_invalidation": MOTIFS_INVALIDATION}


class _Compteur:
    """Compte les octets lus du corps d'une requête."""

    def __init__(self, flux):
        self.flux, self.lus = flux, 0

    def read(self, n: int) -> bytes:
        b = self.flux.read(n)
        self.lus += len(b)
        return b


def fabriquer_handler(app: Application, port_ref: dict):
    class Handler(BaseHTTPRequestHandler):
        server_version = "tronconneur"

        def log_message(self, fmt, *args):                  # silencieux : le journal est dans l'interface
            pass

        # ---------- réponses ----------
        def end_headers(self):
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            super().end_headers()

        def _json(self, obj, code=200):
            b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b)

        def _erreur(self, code, msg):
            """`msg` : un texte, ou l'exception dont le message s'affiche (traduisible s'il est un `Texte`)."""
            i18n = de_exception(msg) if isinstance(msg, BaseException) else structure(msg) if isinstance(msg, Texte) else None
            self._json({"erreur": str(msg)} | ({"i18n": i18n} if i18n else {}), code)

        def _hote_ok(self) -> bool:
            h = (self.headers.get("Host") or "").split(":")[0]
            return h in ("127.0.0.1", "localhost") or app.hote_autorise(h)

        def _jeton_ok(self, q) -> bool:
            j = self.headers.get("X-Jeton") or (q.get("t") or [""])[0]
            return secrets.compare_digest(j, app.jeton)

        def _corps(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}") if n else {}

        def _deposer(self, q):
            taille = int(self.headers.get("Content-Length") or 0)
            flux = _Compteur(self.rfile)
            try:
                return self._json(depot.deposer((q.get("lot") or [""])[0], (q.get("nom") or [""])[0], flux, taille))
            except (ValueError, OSError):
                # lire le reste du corps avant de répondre, sinon le navigateur voit une connexion coupée et non le motif
                reste = min(taille, depot.TAILLE_MAX) - flux.lus
                while reste > 0:
                    bloc = self.rfile.read(min(reste, 1 << 20))
                    if not bloc:
                        break
                    reste -= len(bloc)
                raise

        # ---------- statique ----------
        def _statique(self, chemin: str):
            nom = chemin.lstrip("/") or "lancement.html"
            f = (WEB / nom).resolve()
            if WEB not in f.parents or not f.is_file():
                return self._erreur(404, "introuvable")
            b = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", (mimetypes.guess_type(f.name)[0] or "application/octet-stream")
                             + ("; charset=utf-8" if f.suffix in (".html", ".js", ".css") else ""))
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b)

        def _audio(self, q):
            cible = Path((q.get("cible") or [""])[0]).resolve()
            rel = (q.get("f") or [""])[0]
            f = (cible / rel).resolve()
            if not (cible / "manifeste.json").exists() or cible not in f.parents or not f.is_file():
                return self._erreur(404, Texte("srv.audio_introuvable", "fichier audio introuvable"))
            taille = f.stat().st_size
            debut, fin = 0, taille - 1
            plage = self.headers.get("Range")
            if plage and plage.startswith("bytes="):
                a, _, b = plage[6:].partition("-")
                debut = int(a) if a else max(0, taille - int(b))
                fin = int(b) if (a and b) else taille - 1
                fin = min(fin, taille - 1)
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Range", f"bytes {debut}-{fin}/{taille}")
            else:
                self.send_response(200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Type", "audio/mpeg" if f.suffix.lower() == ".mp3" else "audio/wav")
            self.send_header("Content-Length", str(fin - debut + 1))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with open(f, "rb") as h:
                h.seek(debut)
                self.wfile.write(h.read(fin - debut + 1))

        # ---------- routage ----------
        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if not self._hote_ok():
                return self._erreur(403, Texte("srv.hote_refuse", "hôte refusé"))
            if u.path == "/":
                self.send_response(302)
                self.send_header("Location", f"/lancement.html?t={app.jeton}")
                self.end_headers()
                return
            if not (u.path.startswith("/api/") or u.path == "/audio"):
                return self._statique(u.path)
            if not self._jeton_ok(q):
                return self._erreur(403, Texte("srv.jeton", "jeton absent ou invalide : rouvrir l'adresse affichée au lancement"))
            try:
                if u.path == "/api/catalogue":
                    return self._json(app.catalogue())
                if u.path == "/api/etat":
                    return self._json(app.etat.instantane())
                if u.path == "/api/termes":
                    return self._json({"texte": depot.lire_termes()})
                if u.path == "/api/ls":
                    ch = (q.get("chemin") or [""])[0]
                    return self._json({"racines": racines()} | (lister_dossier(ch) if ch else {}))
                if u.path == "/api/troncons":
                    return self._json(app.troncons((q.get("cible") or [""])[0]))
                if u.path == "/audio":
                    return self._audio(q)
                return self._erreur(404, Texte("srv.route_inconnue", "route inconnue"))
            except (ValueError, KeyError, OSError, RuntimeError, TypeError) as e:
                return self._erreur(400, e)

        def do_POST(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if not self._hote_ok() or not self._jeton_ok(q):
                return self._erreur(403, Texte("srv.acces_refuse", "accès refusé"))
            try:
                if u.path == "/api/deposer":                # corps brut (le fichier), lu au fil de l'eau
                    return self._deposer(q)
                d = self._corps()
                if u.path == "/api/reglages":
                    return self._json({"ok": True, "reglages": depot.enregistrer_reglages(d)})
                if u.path == "/api/termes":
                    return self._json(depot.enregistrer_termes(d.get("texte")))
                if u.path == "/api/lancer":
                    return self._json(app.lancer(d))
                if u.path == "/api/arreter":
                    app.etat.maj(arreter=True)
                    app.etat.log(Texte("srv.log.arret_demande", "arrêt demandé : fin de l'élément en cours"))
                    return self._json({"ok": True})
                if u.path == "/api/decision":
                    t = appliquer_decision(Path(d["cible"]), d["nom"], d["decision"], d.get("auteur", ""))
                    return self._json({"ok": True, "validation": t.get("validation"), "fichier": relatif_troncon(t)})
                if u.path == "/api/controle":
                    t = appliquer_controle(Path(d["cible"]), d["nom"], d["decision"], d.get("motif", ""), d.get("auteur", ""))
                    return self._json({"ok": True, "controle": t.get("controle"), "motif": t.get("motif_controle", "")})
                if u.path == "/api/repechage":
                    t = appliquer_repechage(Path(d["cible"]), d["nom"], d["decision"], d.get("auteur", ""))
                    return self._json({"ok": True, "repeche": bool(t.get("repeche")), "validation": t.get("validation"),
                                       "fichier": relatif_troncon(t),
                                       "repechage": [{"auteur": x["auteur"], "decision": x["decision"]}
                                                     for x in (t.get("repechage") or {}).values()]})
                if u.path == "/api/motif":
                    t = poser_motif(Path(d["cible"]), d["nom"], d.get("motif", ""), d.get("auteur", ""))
                    return self._json({"ok": True, "motif": t.get("motif_invalidation", "")})
                if u.path == "/api/consolider":
                    from .consolidation import consolider
                    b = consolider(Path(d["cible"]), ecart_max_s=float(d.get("ecart_max_s", 2.0)),
                                   duree_max_s=float(d.get("duree_max_s", 30.0)), journal=app.etat.log)
                    return self._json({k: b[k] for k in ("n_troncons_valides", "n_enregistrements", "n_fusionnes", "refus",
                                                          "duree_troncons_s", "duree_enregistrements_s")}
                                      | {"n_frontieres": len(b["frontieres_suspectes"]), "dossier": "consolide/"})
                return self._erreur(404, Texte("srv.route_inconnue", "route inconnue"))
            except (ValueError, KeyError, OSError, RuntimeError, TypeError) as e:
                return self._erreur(400, e)

    return Handler


def servir(port: int = 0, ouvrir: bool = True, page: str = "lancement.html", cible: str | None = None,
           jeton: str | None = None, ecoute: str = "127.0.0.1", hotes: tuple[str, ...] = ()) -> None:
    """`ecoute` : adresse d'écoute (boucle locale par défaut ; « 0.0.0.0 » dans un conteneur, derrière le port publié).
    `hotes` : noms sous lesquels le serveur est joint depuis un autre poste (garde contre le DNS rebinding) ; un jeton
    reste exigé sur toute requête de données."""
    app = Application(jeton, tuple(hotes))
    if cible:
        app.derniere_cible = str(Path(cible).resolve())
    port_ref: dict = {}
    srv = None
    for p in ([port] if port else list(range(8765, 8790)) + [0]):
        try:
            srv = ThreadingHTTPServer((ecoute, p), fabriquer_handler(app, port_ref))
            break
        except OSError:
            continue
    if srv is None:
        raise SystemExit("aucun port local libre")
    port_ref["port"] = srv.server_address[1]
    nom = next((h for h in hotes if h != "*"), "127.0.0.1")
    url = f"http://{nom}:{port_ref['port']}/{page}?t={app.jeton}"
    if cible:
        from urllib.parse import quote
        url += "&cible=" + quote(app.derniere_cible)
    print(f"Tronçonneur {__version__} : interface ouverte à l'adresse\n  {url}\n"
          "Laisser cette fenêtre ouverte pendant l'usage ; la fermer arrête l'outil.", flush=True)
    if ouvrir:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    # processus 1 d'un conteneur : SIGTERM (docker stop) n'a pas d'action par défaut, il faut le prendre en charge soi-même
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
