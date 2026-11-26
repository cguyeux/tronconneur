Septième version alpha du tronçonneur d'appels d'urgence en conteneur Docker autonome, pour essai par les opérateurs du SDIS 01. Elle remplace la 0.3.0a6 : mêmes modèles, même interpréteur ; la décision d'anonymisation passe à la version 6 et les deux pages évoluent.

**Mise à jour depuis la 0.3.0a6** : `git pull` dans le dépôt, puis `sudo sh install.sh maj`. Les données ne bougent pas ; une cible déjà traitée se re-décide sans retranscrire.

**Changements depuis la 0.3.0a6**
- Moins de faux positifs (décision 6) : les mots de discours, le mot « numéro », les désignations génériques de personnes (« la dame », « le monsieur »…) et le message d'accueil du serveur vocal n'écartent plus un tronçon.
- « Âge » et « date » sont toujours recherchées et ne peuvent plus être décochées.
- Repêchage à double écoute : un tronçon écarté sans entité détectée, ou avec une seule entité « personne », entre dans `final/` quand deux écouteurs distincts l'ont jugé sans identifiant ; un avis contraire suffit à le maintenir écarté.
- Dépôt des enregistrements depuis la page de lancement, un sous-dossier par lot sous `source/depot/` ; un fichier déjà présent n'est jamais écrasé.
- Page de lancement réduite au dépôt, aux répertoires et au bouton « Go » ; les réglages passent sur la page « Réglages (administrateur) », enregistrés sur le serveur pour tous les postes (pas de mot de passe distinct du jeton d'accès).
- Bouton « Haut de page » dans les longues listes.
- Correction : les modèles choisis à la main sont de nouveau restaurés à la réouverture de la page.
- Page de validation : motif d'invalidation ; écoute de contrôle d'un échantillon de tronçons écartés.

**Demande aux testeurs** : sur un lot, écoutez aussi les tronçons écartés repêchables et comptez ceux qui portent un identifiant ; le repêchage des tronçons à une seule entité « personne » sera retiré si cette part est nettement supérieure à 20 %.

**Limites** : version alpha, HTTP simple (placer derrière un mandataire HTTPS sur un réseau partagé) ; la détection des identifiants est une aide au tri, la validation à l'écoute reste nécessaire ; essayée sur Docker 27 à 29 et non encore sur les serveurs du SDIS 01.

Les actifs `tronconneur-0.3.0a7.tar.gz.part*` sont les morceaux d'une même archive (`cat` puis `docker load`) ; `SHA256SUMS` en donne les empreintes.
