# Tronçonneur d'appels d'urgence : conteneur Docker (Debian, autonome)

Cette image contient l'outil, son interpréteur Python et tous les modèles d'IA nécessaires (reconnaissance de la langue,
découpage, transcription, détection des identifiants). Elle ne contacte jamais Internet : elle peut tourner sur un
serveur sans accès réseau (`docker run --network none` fonctionne). Elle n'utilise pas de carte graphique.

## Charger l'image

```
docker load -i tronconneur-sdis01-0.2.0.tar.gz
```

## Préparer les dossiers

Créer sur le serveur un dossier de données avec un sous-dossier `source` (les enregistrements des appels, mp3 ou wav) et un
sous-dossier `cible` (vide, les résultats y seront écrits). Le conteneur s'exécute avec l'utilisateur numéro 10001 : ce
dossier doit lui être accessible en écriture.

```
mkdir -p /srv/tronconneur/source /srv/tronconneur/cible
chown -R 10001 /srv/tronconneur/cible
```

## Lancer l'application web

Choisir un secret (le jeton d'accès) puis lancer :

```
docker run -d --name tronconneur --restart unless-stopped -p 8765:8765 -e TRONCONNEUR_JETON=CHOISIR-UN-SECRET -v /srv/tronconneur:/donnees tronconneur-sdis01:0.2.0
```

Depuis un poste du réseau, ouvrir dans le navigateur (Windows, Firefox, Chrome ou Edge) :

```
http://NOM-DU-SERVEUR:8765/lancement.html?t=CHOISIR-UN-SECRET
```

Sans le jeton dans l'adresse, le serveur refuse toute requête de données. Si le jeton n'est pas fourni au lancement, un jeton
aléatoire est tiré et affiché dans les journaux (`docker logs tronconneur`). Pour limiter l'accès au serveur lui-même,
publier le port sur la seule boucle locale (`-p 127.0.0.1:8765:8765`) puis passer par un tunnel ou un mandataire inverse.

## Utiliser

Sur la page de lancement : source `/donnees/source`, cible `/donnees/cible/<un nom neuf>`, puis Go. La progression
s'affiche. Quand la passe est finie, la page de validation permet d'écouter chaque tronçon (V valide, I invalide, U annule).
Les tronçons validés sont rangés par langue dans `final/` de la cible. Les résultats restent dans le dossier de données du
serveur et ne quittent jamais la machine.

Sans carte graphique, compter environ 2,5 fois la durée de l'audio avec le modèle de transcription le plus précis
(« turbo ») et environ 3 fois moins avec « small ». Une passe de deux appels de quelques minutes prend de 3 à 5 minutes.

## Arrêter, mettre à jour

```
docker stop tronconneur
```

Les résultats sont sur le disque du serveur (`/srv/tronconneur`), pas dans le conteneur : charger une nouvelle image et relancer
la commande ci-dessus suffit.

## Ce que cette image ne fait pas

Elle ne chiffre pas le trafic (HTTP simple) : sur un réseau partagé, la placer derrière le mandataire inverse HTTPS de
l'établissement. Le jeton protège l'accès aux données mais il circule dans l'adresse : ne pas le publier. L'anonymisation
est une aide au tri ; chaque tronçon est ensuite validé à l'écoute par une personne.
