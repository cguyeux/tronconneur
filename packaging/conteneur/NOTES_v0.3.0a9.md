Ninth alpha of the emergency call segmenter, as a self-contained Docker image. Same models and interpreter as 0.3.0a8; only the tool's code changes.

**Installation and user guide in English: [README.en.md](https://github.com/cguyeux/tronconneur/blob/main/README.en.md)**

**Changes since 0.3.0a8**
- The web pages can be displayed in English, Portuguese, Spanish or French (list at the top of each page; the choice is kept by the browser). Portuguese and Spanish wording not yet reviewed by a native speaker.
- The reasons for setting a segment aside are written in plain words.
- The file chooser button is now translated.
- Files written in the output folder are unchanged.

**Limits**: alpha version, plain HTTP (put it behind an HTTPS proxy on a shared network); identifier detection is an aid, listening remains necessary; Portuguese has been tried on a few sentences of read speech only, never on emergency calls. The installation script prints French messages (translated in the guide).

---

Neuvième version alpha du tronçonneur, en conteneur Docker autonome. Mêmes modèles et même interpréteur que la 0.3.0a8 ; seul le code de l'outil change.

**Changements depuis la 0.3.0a8** : interface en français, portugais, espagnol ou anglais (liste en haut de chaque page, choix gardé par le navigateur) ; motifs d'écart affichés en clair ; notice en anglais. Les fichiers produits ne changent pas. Mise à jour : `git pull` puis `sudo sh install.sh maj`.

Les actifs `tronconneur-0.3.0a9.tar.gz.part*` sont les morceaux d'une même archive (`cat` puis `docker load`) ; `SHA256SUMS` en donne les empreintes.
