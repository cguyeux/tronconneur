Troisième version alpha du tronçonneur d'appels d'urgence en conteneur Docker autonome, pour essai par les opérateurs du SDIS 01. Elle remplace la 0.3.0a2 : mêmes modèles, même interpréteur, tri des identifiants plus strict (version de décision 4).

**Installation** : `git clone https://github.com/cguyeux/tronconneur.git && cd tronconneur && sudo sh install.sh` (serveur Debian avec Docker, environ 2,4 Go à télécharger). Mise à jour depuis la 0.3.0a2 : `sudo sh install.sh maj` dans le dépôt mis à jour. Mode d'emploi : `README.md`.

**Changements depuis la 0.3.0a2**
- Tri des identifiants : les données de santé (maladie, traitement) sont cochées par défaut, et le seuil de confiance du détecteur est abaissé à 0,15 pour les dates, les origines et les adresses. Sur un corpus de 427 tronçons d'essai, 20 tronçons de plus sont écartés, dont 6 des 10 fuites d'identifiant repérées à la main ; l'écoute de 75 tronçons retenus tirés au hasard n'a révélé aucun identifiant. Une cible produite par la 0.3.0a2 est re-décidée automatiquement à la prochaine passe sur le même dossier, sans retranscription, et les validations des tronçons déplacés sont révoquées.
- Page de validation : si un fichier `echantillon_ecoute.json` (liste de noms de tronçons) est présent à la racine d'une cible, la page ne propose que ces tronçons, pour écouter un tirage reproductible plutôt que tout le lot.

**Limite connue, non corrigée dans cette version** : un tronçon sans parole (silence, bruit) peut être transcrit par Whisper d'une formule toute faite (« Thank you », « Merci ») et compter comme retenu ; il faut l'invalider à l'écoute. Un filtre est à l'étude.

**Autres limites** : version alpha, HTTP simple (placer derrière un mandataire HTTPS sur un réseau partagé) ; la détection des identifiants est une aide au tri, la validation à l'écoute reste nécessaire ; essayée sur Docker 27 à 29 et non encore sur les serveurs du SDIS 01.

Les actifs `tronconneur-0.3.0a3.tar.gz.part*` sont les morceaux d'une même archive (`cat` puis `docker load`) ; `SHA256SUMS` en donne les empreintes.
