Deuxième version alpha du tronçonneur d'appels d'urgence en conteneur Docker autonome, pour essai par les opérateurs du SDIS 01. Elle remplace la 0.3.0a1 : mêmes modèles, même interpréteur, code de l'outil mis à jour.

**Installation** : `git clone https://github.com/cguyeux/tronconneur.git && cd tronconneur && sudo sh install.sh` (serveur Debian avec Docker, environ 2,4 Go à télécharger). Mise à jour depuis la 0.3.0a1 : `sudo sh install.sh maj` dans le dépôt mis à jour. Mode d'emploi : `README.md`.

**Changements depuis la 0.3.0a1**
- Tri des identifiants reproductible d'un processus à l'autre : le détecteur GLiNER reçoit ses étiquettes dans un ordre fixe (version de décision 3). Une cible produite par la 0.3.0a1 est re-décidée automatiquement à la prochaine passe sur le même dossier, sans retranscription.
- `install.sh` : variable `ADRESSE` pour publier le port sur une seule adresse du serveur (Docker contourne le pare-feu de l'hôte ; sur un serveur à interface publique, poser l'adresse du réseau local) ; barre de progression du téléchargement depuis un dépôt privé.
- README : espace disque réel (6,6 Go sur un Docker à magasin containerd), consigne de sécurité sur l'exposition du port.

**Vérifié avant publication** : 79 tests automatiques ; installation réelle de la 0.3.0a1 puis de cette version depuis la release sur un second serveur (Ubuntu 22.04, Docker 29.1) ; passe complète de deux appels et service de l'interface sous `docker run --network none` ; jeton d'accès exigé sur toute requête de données.

**Limites connues** : version alpha, HTTP simple (placer derrière un mandataire HTTPS sur un réseau partagé) ; la détection des identifiants est une aide au tri, la validation à l'écoute reste nécessaire ; essayée sur Docker 27 à 29 et non encore sur les serveurs du SDIS 01.

Les actifs `tronconneur-0.3.0a2.tar.gz.part*` sont les morceaux d'une même archive (`cat` puis `docker load`) ; `SHA256SUMS` en donne les empreintes.
