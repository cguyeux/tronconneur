Sixième version alpha du tronçonneur d'appels d'urgence en conteneur Docker autonome, pour essai par les opérateurs du SDIS 01. Elle remplace la 0.3.0a5 : mêmes modèles, même interpréteur, même tri (version de décision 5) ; elle ajoute les profils de machine et corrige le dossier temporaire de l'installation.

**Installation** : `git clone https://github.com/cguyeux/tronconneur.git && cd tronconneur && sudo sh install.sh` (serveur Debian avec Docker, environ 2,4 Go à télécharger). Mise à jour depuis la 0.3.0a5 : `sudo sh install.sh maj` dans le dépôt mis à jour. Mode d'emploi : `README.md`.

**Changements depuis la 0.3.0a5**
- Profils de machine : `base` (Whisper small, faisceau 1), `cpu` (Whisper large-v3-turbo, faisceau 5, réglage de référence), `gpu` (turbo fp16) et `gpu_haut` (large-v3 fp16). `tronconneur modeles` annonce les cœurs, la mémoire et la carte graphique visibles et le profil conseillé ; `tronconneur run --profil auto|base|cpu|gpu|gpu_haut` applique les réglages, la page de lancement propose le choix. Le tri des identifiants est le même pour tous (GLiNER et règles) : seules la langue et la transcription changent. Les écarts de qualité entre profils sont mesurés sur la seule vitesse et la part de tronçons retenus, non sur des appels écoutés. Dans l'image Docker, qui n'a pas de pilote graphique, seuls `base` et `cpu` sont disponibles.
- Installation : les morceaux de l'image (environ 2,4 Go) sont téléchargés dans le dossier de données et non dans `/tmp`, avec un contrôle de la place libre (3 Go) avant le premier octet, et une erreur de téléchargement indique le code de curl et la place restante. Un `curl: (23) Failed writing body` sur un serveur dont `/tmp` est petit ou en mémoire ne doit plus arriver.
- Modèle XLM-R fp16 : le script de préparation sait le produire (poids en fp16, calcul en fp32) ; il n'est pas dans l'image, l'union GLiNER et XLM-R n'ayant rien rattrapé sur la 911.

**Limites** : version alpha, HTTP simple (placer derrière un mandataire HTTPS sur un réseau partagé) ; la détection des identifiants est une aide au tri, la validation à l'écoute reste nécessaire ; essayée sur Docker 27 à 29 et non encore sur les serveurs du SDIS 01.

Les actifs `tronconneur-0.3.0a6.tar.gz.part*` sont les morceaux d'une même archive (`cat` puis `docker load`) ; `SHA256SUMS` en donne les empreintes.
