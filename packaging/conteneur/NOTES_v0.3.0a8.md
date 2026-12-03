Huitième version alpha du tronçonneur d'appels d'urgence en conteneur Docker autonome, pour essai par les opérateurs du SDIS 01. Elle remplace la 0.3.0a7 : mêmes modèles, même interpréteur ; seul le code de l'outil change.

**Mise à jour depuis la 0.3.0a6 ou la 0.3.0a7** (depuis la 0.3.0a6, lire aussi les notes de la 0.3.0a7, dont les changements sont inclus) : `git pull` dans le dépôt, puis `sudo sh install.sh maj`. Les données ne bougent pas.

**Avant de relancer un lot déjà traité** : un nouveau tri applique la durée minimale de 3 secondes, et les tronçons plus courts déjà validés perdent leur validation (ils sont déplacés, non supprimés). Pour les garder, mettre « Durée minimale d'écoute » à 0 sur la page des réglages avant de relancer.

**Changements depuis la 0.3.0a7**
- Durée minimale d'écoute : les tronçons de moins de 3 secondes sont écartés de l'écoute par défaut. Le réglage figure sur la page « Réglages (administrateur) » (0 coupe le filtre) et en ligne de commande (`--duree-min`). Un tronçon ainsi écarté se repêche comme les autres.
- Liste de termes à bannir propre au site (noms de bâtiments, de personnes, éléments de sécurité) : saisie sur la page des réglages ou donnée par `--termes`. La liste est une aide : sur nos mesures, une part importante des noms est transcrite trop différemment pour être reconnue.
- Portugais ajouté aux langues reconnues. Essayé sur six phrases de parole lue publique seulement, sur aucun appel d'urgence.
- Correction : un profil de machine nommé est réappliqué à la restauration des réglages ; la page ne peut plus afficher un profil et utiliser d'autres modèles. Si un poste a servi avec la 0.3.0a6 ou la 0.3.0a7, vérifier une fois les modèles affichés sur la page des réglages.

**Limites** : version alpha, HTTP simple (placer derrière un mandataire HTTPS sur un réseau partagé) ; la détection des identifiants est une aide au tri, la validation à l'écoute reste nécessaire ; non encore essayée sur les serveurs du SDIS 01 dans cette version.

Les actifs `tronconneur-0.3.0a8.tar.gz.part*` sont les morceaux d'une même archive (`cat` puis `docker load`) ; `SHA256SUMS` en donne les empreintes.
