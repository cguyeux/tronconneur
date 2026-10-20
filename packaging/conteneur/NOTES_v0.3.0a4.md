Quatrième version alpha du tronçonneur d'appels d'urgence en conteneur Docker autonome, pour essai par les opérateurs du SDIS 01. Elle remplace la 0.3.0a3 : mêmes modèles, même interpréteur, un tronçon sans parole n'est plus retenu (version de décision 5).

**Installation** : `git clone https://github.com/cguyeux/tronconneur.git && cd tronconneur && sudo sh install.sh` (serveur Debian avec Docker, environ 2,4 Go à télécharger). Mise à jour depuis la 0.3.0a3 : `sudo sh install.sh maj` dans le dépôt mis à jour. Mode d'emploi : `README.md`.

**Changements depuis la 0.3.0a3**
- Tronçons sans parole : Whisper transcrit parfois un silence ou un bruit par une formule toute faite (« Thank you », « Merci », « We'll be right back »). Ces tronçons sont désormais écartés (motif `transcription:sans_parole`) quand la probabilité de parole maximale mesurée par Silero sur le tronçon est sous 0,40. Sur 427 tronçons d'essai, 16 sont sous ce seuil, dont 13 retenus par la 0.3.0a3 (11 « Thank you », « We'll be right back », « What's going on, sir? »), et aucun autre tronçon court retenu n'est touché (38 examinés, tous à 0,71 ou plus) : 221 tronçons retenus deviennent 208. Sur les 10 appels du SDIS 01, un seul tronçon (« Merci, merci. ») est touché par ce filtre. La mesure de chaque tronçon est inscrite dans le manifeste (`parole_max`) et le seuil (0,40, au centre de l’intervalle entre le dernier tronçon sans parole, 0,37, et la première parole, 0,45) se règle (`seuil_parole`, 0 coupe le filtre).
- Une cible produite par la 0.3.0a3 est re-décidée automatiquement à la prochaine passe sur le même dossier, sans retranscription ni nouveau découpage, mais en relisant l'audio de la source une fois pour la mesure ; les validations des tronçons déplacés sont révoquées.

**Limite** : le tronçon « What's going on, sir? » (11 s, probabilité de parole maximale 0,17) est écarté alors qu'il contient peut-être de la parole faible ; il n'a pas été réécouté.

**Autres limites** : version alpha, HTTP simple (placer derrière un mandataire HTTPS sur un réseau partagé) ; la détection des identifiants est une aide au tri, la validation à l'écoute reste nécessaire ; essayée sur Docker 27 à 29 et non encore sur les serveurs du SDIS 01.

Les actifs `tronconneur-0.3.0a4.tar.gz.part*` sont les morceaux d'une même archive (`cat` puis `docker load`) ; `SHA256SUMS` en donne les empreintes.
