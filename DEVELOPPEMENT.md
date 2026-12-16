# Tronçonneur d'appels d'urgence : notes de développement

Installation et usage pour un service : voir `README.md`. Ce fichier décrit l'architecture et les commandes de développement.

Outil local, hors ligne, pour constituer un corpus désensibilisé à partir d'enregistrements d'appels d'urgence. Il
reconnaît la langue de chaque appel, le découpe en tronçons de la taille d'une phrase, transcrit chaque tronçon, met de
côté tout tronçon qui contient un identifiant (nom, adresse, numéro, âge…), puis fait valider à l'écoute, par une
personne, les tronçons restants. Les tronçons validés sont rangés par langue dans `final/`.

Conçu pour être posé chez un producteur de données (SDIS, CERN, plateforme e-call) sur un PC portable : Linux, Windows
ou macOS, sans installation, sans Internet, modèles embarqués. Projet IAppels, institut FEMTO-ST.

## Formes distribuées

Conteneur Docker Debian autonome (livraison de référence depuis le 2026-10-15, `packaging/conteneur/`, `install.sh`) ; archive
Linux autonome (`packaging/`, `lancer.sh`), dont le conteneur est construit. Les runtimes Windows et macOS prévus à
l'origine (`construire_runtime.py`, lanceurs) sont en sommeil.

## Chaîne de traitement

| Étape | Moteur | Choix proposés (qualité attendue décroissante) |
|---|---|---|
| Langue de l'appel | Whisper (CTranslate2), distribution restreinte aux langues cochées, classe « autre » | large-v3-turbo, medium, small (int8) ; large-v3, turbo (fp16, GPU) |
| Découpage | Silero VAD v6 (ONNX), diarisation pyannote 3.0 + plongements (sherpa-onnx), ou les deux | VAD haut rappel, VAD par défaut, énergie ; WeSpeaker, CAM++ |
| Transcription | Whisper, `vad_filter=False`, langue imposée | idem langue |
| Identifiants | GLiNER multi PII (exécuteur ONNX maison), XLM-R EU PII, règles multilingues | GLiNER + règles, XLM-R + règles, règles seules |

Un tronçon n'est déclaré anonyme que si aucune entité d'une catégorie cochée n'est détectée, que la confiance de la
transcription atteint le seuil et que le transcrit n'est ni vide ni halluciné. L'ordre « qualité attendue » vient de la
littérature et du banc IAppels ; il n'est pas mesuré sur des appels réels. Le faisceau de décodage de Whisper se règle
(5 par défaut, 1 pour aller plus vite sur processeur).

## Reprise et re-décision

Chaque étape écrit ses résultats dans `<cible>/.travail/` (la transcription tronçon par tronçon) : relancer la même
configuration sur la même cible reprend là où le travail s'était arrêté. Deux empreintes gouvernent la relance :

- l'empreinte **lourde** (source, mode, modèles de langue, découpage et transcription, langues, faisceau, format) ne peut
  pas changer sur une cible existante : il faut une cible neuve ;
- l'empreinte de **décision** (détecteur d'identifiants, catégories, seuil de confiance, version de la logique de
  décision) peut changer : les verdicts sont recalculés sans retranscrire, les tronçons dont le statut change sont
  **déplacés** (jamais réextraits ni dupliqués), et une validation humaine d'un tronçon désormais jugé non anonymisé est
  **révoquée** (il quitte `final/`, la ligne `revoque` est écrite dans `validation.jsonl`).

`tronconneur redecider <cible> [--identifiants …] [--categories …] [--seuil-confiance …]` rejoue le tri d'une cible avec
le détecteur courant, depuis l'interface il suffit de relancer sur la même cible en ne changeant que la section 5.

## Sorties

`tronçon_x_y.<wav|mp3>` et `tronçon_x_y.txt`, où `x` numérote le fichier source et `y` le tronçon ; `README.md` et
`manifeste.json` portent la table de correspondance (sensible, reste chez le producteur) ; `final/<langue>/` reçoit par
déplacement les tronçons validés, avec un `README.md` sans chemin source.

## Développement

Texte de l'interface : ajouter la clé dans les quatre fichiers `web/i18n/*.json`, puis l'appeler par `data-i18n="…"` (HTML),
`ref("…")` (JavaScript) ou `Texte("srv.…", "modèle français")` (message du serveur) ; `tests/test_i18n.py` contrôle l'ensemble.

```
uv sync
uv run pytest
uv run tronconneur modeles                       # modèles présents sous ./modeles et options par étape
uv run tronconneur                               # interface
uv run tronconneur run --source S --cible C      # sans interface
uv run tronconneur redecider C                   # rejouer le tri d'une cible déjà transcrite
```

Modèles : `scripts/preparer_modeles.py` (machine de build, réseau, torch pour la conversion int8 de Whisper) ;
équivalence de l'exécuteur GLiNER ONNX : `scripts/equivalence_gliner.py`. Archives : `packaging/construire_runtime.py`
sur chaque système (CI GitHub Actions), puis `packaging/assembler.py` sur la machine qui détient les modèles.

Fonctions reprises par copie (provenance en tête de fichier) du banc IAppels (`iappels/bench`) : seuillage VAD à
hystérésis et inférence Silero.

CI GitHub Actions : le fichier `packaging/ci/tests.yml` (tests sur Linux à chaque poussée) est à remettre sous `.github/workflows/` dès que le jeton `gh` porte le droit `workflow` (`gh auth refresh -s workflow`) ; sans ce droit, GitHub refuse la poussée.
