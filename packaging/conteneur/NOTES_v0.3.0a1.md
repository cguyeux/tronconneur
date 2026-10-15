Première version alpha du tronçonneur d'appels d'urgence en conteneur Docker autonome, pour essai par les opérateurs du SDIS 01.

**Installation** : `git clone https://github.com/cguyeux/tronconneur.git && cd tronconneur && sudo sh install.sh` (serveur Debian avec Docker, environ 3 Go à télécharger). Le script vérifie les empreintes, charge l'image, démarre l'outil et affiche le lien à donner aux opérateurs. Mode d'emploi : `README.md`.

**Contenu de l'image** (3,3 Go) : application web, interpréteur Python, modèles Whisper large-v3-turbo, medium et small (int8), Silero VAD v6, pyannote segmentation 3.0, WeSpeaker et CAM++, GLiNER multi-PII (fp16). Aucun accès réseau nécessaire ; mode processeur uniquement (pas de carte graphique requise).

**Vérifié avant publication** : 78 tests automatiques ; passe complète de deux appels et service de l'interface sous `docker run --network none` ; jeton d'accès exigé sur toute requête de données.

**Limites connues** : version alpha, HTTP simple (placer derrière un mandataire HTTPS sur un réseau partagé) ; la détection des identifiants est une aide au tri, la validation à l'écoute reste nécessaire ; le tri par GLiNER présente une petite variabilité de score d'une passe à l'autre (en cours d'analyse) ; essayée sur Docker 29 et non encore sur les serveurs du SDIS 01.

Les actifs `tronconneur-0.3.0a1.tar.gz.part*` sont les morceaux d'une même archive (`cat` puis `docker load`) ; `SHA256SUMS` en donne les empreintes.
