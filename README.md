# Tronçonneur d'appels d'urgence

*English installation and user guide: [README.en.md](README.en.md). Guia em português: [README.pt.md](README.pt.md)*

Outil pour constituer, à partir d'enregistrements d'appels d'urgence, un corpus de travail désensibilisé : il reconnaît
la langue de chaque appel, le découpe en tronçons de la taille d'une phrase, transcrit chaque tronçon, met de côté tout
tronçon où il détecte un identifiant (nom, adresse, numéro, âge…), puis fait valider à l'écoute, par une personne, les
tronçons restants. Les tronçons validés sont rangés par langue.

Il est livré sous forme d'une image Docker **autonome** : l'interpréteur, l'application web et tous les modèles d'IA sont
dedans. Elle ne contacte jamais Internet et fonctionne sur un serveur sans accès réseau. Elle n'a pas besoin de carte
graphique. Les enregistrements et les résultats restent sur le disque du serveur.

Projet IAppels, institut FEMTO-ST (CNRS UMR 6174), Université Marie et Louis Pasteur. **Version alpha** : destinée aux
essais des opérateurs, pas encore à un usage de production.

## Installation en trois commandes (serveur Debian avec Docker)

Prérequis : un serveur Debian (ou autre Linux) 64 bits, 8 Go de mémoire, 12 Go d'espace disque, avec Docker installé
(paquets `docker-ce` : https://docs.docker.com/engine/install/debian/), et un accès Internet le temps du téléchargement
de l'image (environ 3 Go). Sans Internet sur le serveur : télécharger l'image ailleurs, voir plus bas.

```
git clone https://github.com/cguyeux/tronconneur.git
cd tronconneur
sudo sh install.sh
```

Si le dépôt demande une authentification, créer un jeton GitHub (Settings, Developer settings, Personal access tokens)
et le donner au script : `sudo GITHUB_TOKEN=JETON sh install.sh`.

Le script télécharge l'image depuis la page des versions de ce dépôt, vérifie ses empreintes SHA-256, la charge dans
Docker, crée le dossier de données `/srv/tronconneur` (avec `source/` et `cible/`), tire un jeton d'accès, démarre
l'outil et affiche le **lien à donner aux opérateurs**, de la forme :

```
http://NOM-DU-SERVEUR:8765/lancement.html?t=JETON
```

Le lien contient le jeton : sans lui, le serveur refuse toute requête. Ne pas le publier ; `sudo sh install.sh lien` le
réaffiche. Le jeton est conservé dans `/srv/tronconneur/.jeton`.

Autres commandes : `install.sh etat`, `install.sh diagnostic`, `install.sh arreter`, `install.sh demarrer`, `install.sh maj` (passer à la version
indiquée par la variable `VERSION`). Variables modifiables avant la commande : `DONNEES` (dossier de données, défaut
`/srv/tronconneur`), `PORT` (défaut 8765), `ADRESSE` (adresse du serveur sur laquelle publier le port, voir Sécurité),
`VERSION`, `IMAGE_FICHIER` (installer depuis un fichier d'image déjà téléchargé, pour un serveur sans Internet),
`GITHUB_TOKEN` (si ce dépôt est privé), `LANGUE` (`fr`, `en` ou `pt`, langue des messages du script ; sans elle, celle du
système, français si aucune n'est réglée).

Espace disque : l'image occupe 3,3 Go, ou le double (6,6 Go) sur un Docker récent qui garde aussi les couches
compressées (magasin d'images containerd) ; le téléchargement passe en plus par un dossier temporaire de 2,4 Go, créé
dans le dossier de données et retiré à la fin. Une installation interrompue (Ctrl-C, session fermée) retire ses
morceaux ; il suffit de relancer la même commande.

## En cas de problème, et pour un retour d'essai

```
sudo sh install.sh diagnostic
```

La commande ne modifie rien. Elle décrit le système, le processeur, la mémoire, la place libre, la version de Docker,
l'image et le conteneur, et vérifie que la page de lancement répond. Sa sortie se copie telle quelle dans un message :
elle ne contient ni le jeton, ni les journaux, ni aucun nom d'enregistrement. Y joindre le message d'erreur affiché, la
durée d'une passe et le navigateur utilisé sur le poste de l'opérateur.

## Langues

Français, anglais, allemand, espagnol, polonais, russe, italien, arabe et portugais. Le portugais (ajouté le 2026-12-03) n'a été
essayé que sur six phrases de parole lue du corpus public FLEURS (portugais du Brésil), passées en qualité téléphonique :
langue reconnue, transcription lisible. Aucun appel d'urgence ni aucun accent européen n'a été essayé, et le taux de fuite
dans cette langue n'est pas mesuré ; un essai avec des appels réels reste nécessaire.

L'interface s'affiche en français, portugais, espagnol ou anglais (liste en haut de chaque page, choix gardé par le
navigateur) ; ce réglage est indépendant des langues des appels et ne change rien aux fichiers produits.

## Pour les opérateurs

1. Déposer les enregistrements à traiter (wav, mp3, m4a, ogg, flac…) depuis la page de lancement : choisir les
   fichiers ou les faire glisser dans le cadre « Déposer des enregistrements » ; ils vont dans un sous-dossier par lot
   (`/srv/tronconneur/source/depot/<lot>` sur le serveur), et la source et la cible se remplissent d'elles-mêmes. La copie
   directe dans `/srv/tronconneur/source` reste possible.
2. Ouvrir le lien dans un navigateur (Windows, Firefox, Chrome ou Edge). La page de lancement propose déjà le dossier
   source (`/donnees/source`, qui est `/srv/tronconneur/source` vu du conteneur) et une cible (`/donnees/cible/passe-1`) ;
   changer le nom de la cible à chaque lot. Les réglages (profil, modèles, langues, catégories écartées) sont sur la
   page « Réglages (administrateur) » ; une fois enregistrés, ils valent pour tous les postes. Cette page n'a pas de mot
   de passe distinct : toute personne qui détient le lien peut l'ouvrir. Les réglages par défaut conviennent ; sur un serveur sans carte graphique,
   compter environ 2,5 fois la durée de l'audio avec le modèle de transcription le plus précis.
3. Cliquer sur Go ; la progression s'affiche. On peut fermer la page et revenir, le traitement continue.
4. Quand la passe est finie, ouvrir la page de validation : chaque tronçon jugé anonyme s'écoute (Espace), se valide (V)
   ou s'invalide (I) ; une décision s'annule (U). Les tronçons validés sont déplacés dans `final/<langue>/` de la cible, avec
   leur transcription ; les tronçons invalidés dans `rejete/` ; ceux que l'outil a écartés restent dans `non_anonymise/`.
5. Une fois la validation terminée, le bouton « Produire le corpus consolidé » de la page de validation (ou
   `tronconneur consolider <cible>`) refusionne les tronçons validés qui se suivent dans l'appel, pour obtenir des
   enregistrements plus longs : si C a été écarté dans A B C D E F, on obtient A+B et D+E+F. L'audio est recoupé dans
   l'appel d'origine, sans recollage des fichiers, et seulement si l'écart entre deux tronçons ne contient pas de parole
   et si le détecteur ne trouve rien dans le texte joint ; au plus 30 s par enregistrement. Résultat dans `consolide/`,
   à côté de `final/` qui ne change pas ; on peut relancer après de nouvelles validations.
6. Les résultats sont dans `/srv/tronconneur/cible/<nom de la cible>` sur le serveur : `final/` (tronçons) et `consolide/`
   (enregistrements plus longs) sont le corpus désensibilisé ; `README.md` et `manifeste.json` y gardent la correspondance avec les appels d'origine, et sont donc
   sensibles.

Le champ « Durée minimale d'écoute » de la page de réglages (3 secondes par défaut, 0 pour couper le filtre, en ligne de
commande `--duree-min`) écarte de l'écoute les tronçons plus courts que cette durée, que le détecteur d'identifiants ait vu
quelque chose ou non ; un tronçon ainsi écarté se repêche comme les autres.

Une cible traitée avant la 0.3.0a8 n'a pas cette durée enregistrée : un nouveau tri lui applique les 3 secondes, et un tronçon
plus court déjà validé quitte `final/` (ligne `revoque` dans `validation.jsonl`). Pour le garder, mettre le champ à 0 avant
de relancer, ou donner `--duree-min 0` à `tronconneur redecider`.

La détection des identifiants est une aide au tri, pas une garantie : la validation à l'écoute est ce qui rend un tronçon
publiable. Un tronçon invalidé n'est jamais perdu : il est déplacé, pas supprimé.

## Ce qui peut sortir du service et ce qui doit rester

Seuls `final/` et les enregistrements de `consolide/` sont destinés à sortir, sous convention. Tableau relu contre le code
(`sortie.py`, `consolidation.py`) ; la première version vient du texte de l'article IAppels « Environnement SDIS ».

| Dossier ou fichier de la cible | Contenu | Statut |
|---|---|---|
| `final/<langue>/` | tronçons validés à l'écoute, transcriptions, `README.md` sans chemin source | peut être partagé sous convention |
| `consolide/<langue>/`, `consolide/README.md` | enregistrements refusionnés `segment_<x>_<n>`, leur `.txt`, README sans chemin source | peut être partagé sous convention |
| `consolide/manifeste.json` | noms des tronçons, textes, et surtout `frontieres_suspectes` qui cite le texte des entités détectées | jamais |
| `source/` (hors cible) | enregistrements d'origine | jamais |
| `manifeste.json`, `README.md` de la cible | correspondance de chaque tronçon avec son appel source, décisions et motifs | jamais : permet la ré-identification |
| `<langue>/non_anonymise/` | tronçons écartés par l'outil | jamais |
| `<langue>/rejete/` | tronçons invalidés à l'écoute | jamais |
| `<langue>/anonymise/` | candidats pas encore écoutés | jamais |
| `.travail/` | cache : toutes les transcriptions, tous les bornages, tous les scores, anciens `consolide.<date>` | jamais |
| `validation.jsonl`, `controle.jsonl`, `repechage.jsonl`, `echantillon_ecoute.json` | journaux des décisions humaines (date, tronçon, décision, auteur, motif) et échantillon de contrôle | à garder chez le producteur ; ne partager que des comptes |

Deux réserves. Un tronçon validé reste un enregistrement de voix, et sa transcription peut contenir un identifiant que
l'écouteur n'a pas remarqué : le corpus est désensibilisé, pas anonyme, et la convention doit le dire. Les noms
`tronçon_<x>_<y>` et `segment_<x>_<n>` gardent le numéro `x` de l'appel : ils ne révèlent pas le fichier source, mais
permettent de savoir quels tronçons viennent du même appel.

## Mise à jour, arrêt, désinstallation

```
sudo VERSION=0.3.0a9 sh install.sh maj     # nouvelle version (ici 0.3.0a9, à adapter) : les données ne bougent pas
sudo sh install.sh arreter
sudo docker rm -f tronconneur && sudo docker image rm tronconneur:0.3.0a9    # désinstaller ; /srv/tronconneur reste
```

## Sécurité, en deux mots

Le trafic est en HTTP simple sur le réseau local : sur un réseau partagé, placer l'outil derrière le mandataire inverse
HTTPS de l'établissement. **Docker publie le port en contournant le pare-feu du serveur** (ufw, nftables) : sur un
serveur qui a aussi une interface publique, poser `ADRESSE` sur l'adresse du réseau local (`sudo ADRESSE=192.168.1.10
sh install.sh`), ou `ADRESSE=127.0.0.1` pour n'ouvrir l'outil qu'à la machine elle-même ; sans `ADRESSE`, le port est
ouvert sur toutes les interfaces. Toute requête de données exige le jeton. Le conteneur s'exécute sans privilège
(utilisateur 10001), sans réseau sortant nécessaire, et ne contient aucune donnée d'appel.

## Pour les développeurs

Architecture, commandes de développement, construction de l'image : `DEVELOPPEMENT.md` et `packaging/conteneur/`.

## Repêcher un tronçon écarté à tort (double écoute)

Dans l'onglet des écartés de la page de validation, un tronçon écarté sans aucune entité détectée, ou avec une seule
entité « personne », peut être repêché. Chaque écouteur saisit son nom en haut de la page puis répond « Sans identifiant »
(touche V) ou « Avec identifiant » (touche I) ; il peut retirer son avis (touche U). Le tronçon entre dans `final/<langue>/`
quand deux écouteurs de noms différents l'ont jugé sans identifiant ; un seul avis « avec identifiant » le maintient ou le
remet dans `non_anonymise/`. Les tronçons écartés par une règle (téléphone, courriel…), avec plusieurs entités ou avec une
seule entité d'une autre catégorie ne se repêchent pas. L'outil compare les noms saisis et ne vérifie pas les identités.

Les catégories « âge » et « date » sont toujours recherchées et ne peuvent pas être décochées.

## Liste de termes à bannir propre au site

Dans l'interface web, l'administrateur saisit la liste dans la page des réglages (adresse en `#admin`, section « Ce qui rend un
tronçon non anonyme ») : elle est gardée sur le serveur à côté des réglages (`.termes.txt`) et s'applique à chaque lancement ; le
navigateur n'envoie jamais de chemin. En ligne de commande, un fichier texte UTF-8, un terme par ligne (`#` ouvre un commentaire), donné par `--termes <fichier>` à `tronconneur run`
ou `tronconneur redecider` (`--sans-termes` la retire d'une cible), fait écarter tout tronçon dont le transcrit contient un
de ces termes : noms de bâtiments, de personnes, éléments de sécurité du site. Un terme peut compter plusieurs mots. La
comparaison ignore casse, accents, ponctuation et espaces, et tolère les déformations de la transcription (aucune faute sous
5 lettres, une de 5 à 11, deux dès 12 ; les chiffres doivent être identiques). Un nom qui diffère d'une lettre d'un terme
est donc écarté aussi. Un tronçon écarté par un terme ne se repêche pas. La liste n'est pas une garantie : un nom que la
transcription écrit à plus d'une lettre du terme (plus de deux dès 12 lettres, aucune faute sous 5) n'est pas reconnu et son
tronçon reste dans le corpus. Mesuré par approche, en cherchant les noms détectés par Whisper turbo dans les transcrits de Whisper small sur les mêmes appels,
environ la moitié des noms ne sont pas retrouvés (retrouvés : 51 % sans tolérance et 57 % avec sur la 911, 46 % et 55 % au SDIS 01) : le plus souvent le
modèle a entendu autre chose, non une lettre de travers, et aucune comparaison tolérante n'y change rien. Le taux sur la liste
réelle d'un site reste à mesurer.
Lister aussi les variantes d'écriture courantes d'un nom, et l'écouter à la validation, reste nécessaire. Le contenu de la liste n'est écrit dans aucun
fichier de la cible : seule son empreinte y figure, de quoi rejouer le tri sans retranscrire quand elle change.

## Écoute de contrôle d'un échantillon d'écartés

Pour mesurer ce que l'outil écarte à tort (ou à raison), déposer à la racine d'une cible un fichier `echantillon_ecoute.json`
(liste de noms de tronçons) puis lancer `tronconneur valider <cible>`. La page restreinte à cet échantillon propose, sur
chaque tronçon écarté, « Sans identifiant » (touche V), « Avec identifiant » (touche I, motif au choix) et « Annuler »
(touche U). Ces décisions sont écrites dans `controle.jsonl` et dans la clé `controle` du manifeste ; aucun fichier ne
bouge et le tronçon reste écarté : un tronçon écarté n'entre jamais dans le corpus par cette voie. Un tronçon repêchable
(section précédente) présente les boutons de repêchage à la place de ceux du contrôle.
