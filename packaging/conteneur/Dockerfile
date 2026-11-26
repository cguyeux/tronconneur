# Tronçonneur d'appels d'urgence : conteneur Debian AUTONOME (runtime Python, modèles d'IA, aucune dépendance réseau).
# Contexte de build = l'archive Linux décompressée (sans le pack GPU) + ce Dockerfile à sa racine :
#   <contexte>/Dockerfile  <contexte>/tronconneur-<version>-linux-x86_64/{app,lib,modeles,python,lancer.sh,...}
# Construction : packaging/conteneur/construire.sh (le contexte est diffusé depuis la machine qui détient les modèles).
# Mise à jour du seul code sur une image existante, sans rediffuser les modèles : Dockerfile.maj.
FROM debian:bookworm-slim
ARG ARCHIVE=tronconneur-0.2.0-linux-x86_64
ARG VERSION=0.2.0
LABEL org.opencontainers.image.title="Tronçonneur d'appels d'urgence" \
      org.opencontainers.image.description="Découpage, transcription et tri anonymisé d'appels d'urgence, hors ligne, modèles embarqués" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.vendor="FEMTO-ST, projet IAppels"
RUN useradd --system --create-home --home-dir /home/tronc --uid 10001 tronc \
 && mkdir -p /donnees/source /donnees/cible && chown -R tronc /donnees
COPY --chown=root:root ${ARCHIVE}/ /opt/tronconneur/
ENV HOME=/home/tronc \
    TRONCONNEUR_ECOUTE=0.0.0.0 \
    TRONCONNEUR_HOTES=* \
    TRONCONNEUR_RACINES=/donnees \
    TRONCONNEUR_SOURCE_DEFAUT=/donnees/source \
    TRONCONNEUR_DEPOT=/donnees/source/depot \
    TRONCONNEUR_CIBLE_DEFAUT=/donnees/cible/passe-1 \
    HF_HUB_OFFLINE=1
USER tronc
WORKDIR /donnees
VOLUME ["/donnees"]
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["/opt/tronconneur/python/bin/python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/lancement.html', timeout=4)"]
# Jeton fixe : docker run -e TRONCONNEUR_JETON=<secret> ; sinon tiré au hasard et affiché dans les journaux du conteneur.
ENTRYPOINT ["/opt/tronconneur/lancer.sh", "serveur", "--sans-navigateur", "--port", "8765"]
