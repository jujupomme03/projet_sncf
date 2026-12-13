# =============================================================================
# Image du pipeline SNCF : collecte (Bash/curl) → prétraitement → dashboard.
# Le conteneur lance run.sh, comme en local : une seule commande pour tout.
# =============================================================================
# Image de base figée : Python 3.12.16, Debian 13 (trixie).
FROM python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# IN_DOCKER=1 : run.sh utilise le Python de l'image (pas de venv), écoute sur
#   0.0.0.0 et n'essaie pas d'ouvrir de navigateur.
# PYTHONDONTWRITEBYTECODE / PYTHONUNBUFFERED : pas de .pyc, logs affichés tout de suite.
ENV IN_DOCKER=1 \
    TZ=Europe/Paris \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# curl : outil de la collecte (étape 1). Rien d'autre, pour garder l'image légère.
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates tzdata \
 && rm -rf /var/lib/apt/lists/*

# Utilisateur sans privilèges : l'application ne tourne jamais en root.
# /app et les dossiers de données lui appartiennent (run.sh peut y poser les droits).
RUN useradd --create-home --uid 1000 --shell /usr/sbin/nologin sncf \
 && mkdir -p /app/data /app/logs \
 && chown -R sncf:sncf /app

WORKDIR /app

# Bibliothèques Python d'abord : cette couche reste en cache tant que
# requirements.txt ne change pas (rebuild rapide quand seul le code change).
COPY --chown=sncf:sncf requirements.txt .
RUN pip install -r requirements.txt

# Code du projet (le .dockerignore exclut venv, données, logs, .git, secrets).
COPY --chown=sncf:sncf . .

USER sncf

EXPOSE 8501

# Le conteneur est « en bonne santé » quand le dashboard répond.
# start-period : laisse le temps à la collecte et au prétraitement.
HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --retries=3 \
  CMD curl -fsS http://localhost:8501/_stcore/health || exit 1

# Arguments passés à « docker run IMAGE … » transmis à run.sh (ex. --no-collect).
ENTRYPOINT ["bash", "run.sh"]
