#!/usr/bin/env bash
# shellcheck source-path=SCRIPTDIR
# =============================================================================
# run.sh — Point d'entrée unique du pipeline SNCF (chef d'orchestre)
#
# Enchaîne les étapes du pipeline :
#   0. Environnement Python         (venv + bibliothèques, créé s'il manque)
#   1. Collecte des données brutes  (Bash + curl)   → scripts/collect.sh
#   2. Prétraitement                (Python/pandas) → src/preprocess.py
#   2 bis. Données de la carte      (Python)        → src/preparer_carte.py
#   3. Dashboard                    (Streamlit)     → app/app.py
#
# Usage : bash run.sh [options]   ou   ./run.sh [options]
#   --no-collect   ne retélécharge pas les données (réutilise data/raw/)
#   --maj-carte    retélécharge aussi les référentiels de la carte
#   -h, --help     affiche l'aide
# =============================================================================
set -euo pipefail
# Droits par défaut des fichiers créés (640) et dossiers (750) : moindre privilège
umask 027

# --- Localisation du projet (aucun chemin en dur) ----------------------------
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC2034  # LOG_TAG est utilisée par les fonctions de utils.sh
LOG_TAG="run"

# =============================================================================
# OPTIONS (lues avant tout le reste : --help ne doit rien lancer)
# =============================================================================

afficher_aide() {
  cat <<'AIDE'
Pipeline SNCF : collecte → prétraitement → carte → dashboard.

Usage : bash run.sh [options]   ou   ./run.sh [options]

Options :
  --no-collect   Ne retélécharge pas les données : réutilise celles de data/raw/
                 (plus rapide pour relancer le dashboard).
  --maj-carte    Retélécharge aussi les référentiels de la carte (réseau ferré,
                 gares, contours des régions). Par défaut, ils ne sont téléchargés
                 que s'ils manquent : ils changent très rarement.
  -h, --help     Affiche cette aide.

Le dashboard s'ouvre ensuite dans le navigateur, sur http://localhost:8501
(Ctrl+C pour l'arrêter). Autre port : STREAMLIT_PORT=8502 ./run.sh
AIDE
}

COLLECTE=1
FORCER_CARTE=0
for option in "$@"; do
  case "$option" in
    --no-collect) COLLECTE=0 ;;
    --maj-carte)  FORCER_CARTE=1 ;;
    -h|--help)    afficher_aide; exit 0 ;;
    *)
      echo "Option inconnue : ${option}" >&2
      echo "" >&2
      afficher_aide >&2
      exit 2
      ;;
  esac
done

# --- Chargement des fonctions de log et de la configuration -------------------
# shellcheck source=scripts/utils.sh
source "${PROJECT_ROOT}/scripts/utils.sh"

if [[ ! -f "${PROJECT_ROOT}/config/config.env" ]]; then
  log_error "Fichier de configuration introuvable : config/config.env"
  exit 1
fi
# shellcheck source=config/config.env
source "${PROJECT_ROOT}/config/config.env"
# Valeurs par défaut si config.env ne les définit pas
: "${VENV_DIR:=.venv}" "${PYTHON_VERSION_MIN:=3.12}" "${STREAMLIT_PORT:=8501}"

# --- Paramètres du dashboard selon l'endroit où il tourne --------------------
if [[ "${IN_DOCKER:-0}" == "1" ]]; then
  ADRESSE_ECOUTE="0.0.0.0"     # joignable depuis l'extérieur du conteneur (port publié par Docker)
  SANS_NAVIGATEUR="true"       # pas de navigateur dans un conteneur
  # Adresse affichée par Streamlit : celle à ouvrir sur l'ordinateur hôte
  # (sinon il affiche aussi l'IP interne du conteneur et l'IP publique, injoignables).
  # PORT_HOTE : port publié côté ordinateur, transmis par docker-compose.yml.
  ADRESSE_AFFICHEE=(--browser.serverAddress localhost
                    --browser.serverPort "${PORT_HOTE:-$STREAMLIT_PORT}")
else
  ADRESSE_ECOUTE="localhost"   # joignable depuis cet ordinateur uniquement
  SANS_NAVIGATEUR="false"      # Streamlit ouvre le navigateur tout seul
  ADRESSE_AFFICHEE=()
fi

# Paramètres transmis aux scripts appelés (les scripts Python ne lisent pas config.env)
export RAW_DIR METADATA_DIR PROCESSED_DIR LOG_DIR
export FORCER_CARTE   # lu par collect.sh : 1 = retélécharger les référentiels de la carte

# --- Fichier de log unique pour toute cette exécution -------------------------
mkdir -p "${PROJECT_ROOT}/${LOG_DIR}"
LOG_FILE="${PROJECT_ROOT}/${LOG_DIR}/pipeline_$(date '+%Y%m%d_%H%M%S').log"
export LOG_FILE   # transmis aux scripts appelés : tout le monde écrit au même endroit

# Python en UTF-8 partout (accents dans les logs et les fichiers, y compris sous Windows)
export PYTHONIOENCODING=utf-8
export PYTHONUTF8=1

# =============================================================================
# FONCTIONS
# =============================================================================

# Empreinte d'un fichier (sha256), pour savoir s'il a changé depuis la dernière fois.
empreinte() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | cut -d' ' -f1
  else
    shasum -a 256 "$1" | cut -d' ' -f1   # macOS
  fi
}

# Affiche le chemin du Python du venv s'il existe et fonctionne (code retour 1 sinon).
python_du_venv() {
  local candidat
  for candidat in "${PROJECT_ROOT}/${VENV_DIR}/Scripts/python" "${PROJECT_ROOT}/${VENV_DIR}/bin/python"; do
    if "$candidat" -c "import sys" >/dev/null 2>&1; then
      echo "$candidat"
      return 0
    fi
  done
  return 1
}

# Étape 0 : prépare l'environnement Python et définit PYTHON_BIN.
#  - Dans Docker (IN_DOCKER=1) : bibliothèques installées dans l'image, pas de venv.
#  - Sinon : crée le venv s'il manque (Python >= PYTHON_VERSION_MIN), puis installe
#    requirements.txt seulement s'il a changé depuis la dernière installation
#    (empreinte gardée dans le venv).
preparer_environnement() {
  if [[ "${IN_DOCKER:-0}" == "1" ]]; then
    find_python
    log_info "Docker : Python de l'image (${PYTHON_BIN}), pas d'environnement virtuel"
    return 0
  fi

  local requirements="${PROJECT_ROOT}/requirements.txt"
  local fichier_empreinte="${PROJECT_ROOT}/${VENV_DIR}/.requirements.sha256"
  local python_systeme="" candidat

  if ! python_du_venv >/dev/null; then
    for candidat in python3 python; do
      if "$candidat" -c "import sys; sys.exit(0 if sys.version_info >= tuple(map(int, '${PYTHON_VERSION_MIN}'.split('.'))) else 1)" \
           >/dev/null 2>&1; then
        python_systeme="$candidat"
        break
      fi
    done
    if [[ -z "$python_systeme" ]]; then
      log_error "Python ${PYTHON_VERSION_MIN} ou plus récent introuvable (python3 / python). Installez-le puis relancez."
      exit 1
    fi
    log_info "Création de l'environnement virtuel ${VENV_DIR} ($("$python_systeme" --version 2>&1))"
    if ! "$python_systeme" -m venv "${PROJECT_ROOT}/${VENV_DIR}"; then
      log_error "Impossible de créer l'environnement virtuel ${VENV_DIR}."
      exit 1
    fi
  fi

  if ! PYTHON_BIN="$(python_du_venv)"; then
    log_error "Environnement virtuel ${VENV_DIR} inutilisable : supprimez-le puis relancez."
    exit 1
  fi

  if [[ ! -f "$fichier_empreinte" || "$(cat "$fichier_empreinte")" != "$(empreinte "$requirements")" ]]; then
    log_info "Installation des bibliothèques (requirements.txt), quelques minutes la première fois..."
    if ! "$PYTHON_BIN" -m pip install --quiet --disable-pip-version-check -r "$requirements"; then
      log_error "Échec de l'installation des bibliothèques (voir le message de pip ci-dessus)."
      exit 1
    fi
    empreinte "$requirements" > "$fichier_empreinte"
    log_info "Bibliothèques installées"
  else
    log_info "Environnement Python à jour (${VENV_DIR}, requirements.txt inchangé)"
  fi
}

# Pose les droits d'accès du projet (moindre privilège, jamais de 777) :
#   dossiers 750 · fichiers 640 · scripts lancés directement 750 · données brutes 440
# .git et le venv sont exclus (le venv contient des exécutables à garder tels quels).
# Un échec (fichier appartenant à un autre utilisateur…) donne un WARN, pas un arrêt.
# Sous Windows (Git Bash), chmod n'a presque pas d'effet : c'est normal.
securiser_droits() {
  local racine="$PROJECT_ROOT" erreurs=0
  local exclus=( \( -path "${racine}/.git" -o -path "${racine}/${VENV_DIR}" \) -prune -o )

  find "$racine" "${exclus[@]}" -type d -exec chmod 750 {} + 2>/dev/null || erreurs=1
  find "$racine" "${exclus[@]}" -type f \
       ! -path "${racine}/run.sh" ! -path "${racine}/scripts/collect.sh" \
       -exec chmod 640 {} + 2>/dev/null || erreurs=1
  chmod 750 "${racine}/run.sh" "${racine}/scripts/collect.sh" 2>/dev/null || erreurs=1
  if [[ -d "${racine}/${RAW_DIR}" ]]; then
    find "${racine}/${RAW_DIR}" -type f -exec chmod 440 {} + 2>/dev/null || erreurs=1
  fi

  if (( erreurs )); then
    log_warn "Droits d'accès : certains fichiers n'ont pas pu être modifiés."
  else
    log_info "Droits d'accès posés : dossiers 750, fichiers 640, scripts 750, données brutes 440"
  fi
}

# Vérifie que le port du dashboard est valide et libre, AVANT la collecte :
# inutile de tout télécharger si le dashboard ne pourra pas démarrer.
verifier_port() {
  if [[ ! "$STREAMLIT_PORT" =~ ^[0-9]+$ ]] || (( STREAMLIT_PORT < 1024 || STREAMLIT_PORT > 65535 )); then
    log_error "Port invalide : '${STREAMLIT_PORT}' (attendu : un nombre entre 1024 et 65535)."
    exit 1
  fi
  # Test : réserver le port un instant, comme le fera Streamlit.
  # SO_REUSEADDR (hors Windows) : un port tout juste libéré par un Ctrl+C n'est pas
  # signalé à tort comme occupé ; un port réellement utilisé l'est toujours.
  if ! "$PYTHON_BIN" - "$ADRESSE_ECOUTE" "$STREAMLIT_PORT" <<'PY'
import os, socket, sys
adresse, port = sys.argv[1], int(sys.argv[2])
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
if os.name != "nt":
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    s.bind((adresse, port))
except OSError:
    sys.exit(1)
finally:
    s.close()
PY
  then
    log_error "Port ${STREAMLIT_PORT} déjà utilisé (un autre dashboard tourne peut-être encore)."
    log_error "Arrêtez-le (Ctrl+C dans son terminal) ou choisissez un autre port : STREAMLIT_PORT=8502 ./run.sh"
    exit 1
  fi
  log_info "Port ${STREAMLIT_PORT} libre pour le dashboard"
}

# Avec --no-collect : vérifie que les données brutes existent déjà.
verifier_donnees_brutes() {
  local dataset_id manquants=()
  for dataset_id in "${DATASETS[@]}"; do
    if [[ ! -s "${PROJECT_ROOT}/${RAW_DIR}/${dataset_id}.${EXPORT_FORMAT}" ]]; then
      manquants+=("$dataset_id")
    fi
  done
  if (( ${#manquants[@]} > 0 )); then
    log_error "--no-collect : données brutes absentes (${manquants[*]}). Relancez sans --no-collect."
    exit 1
  fi
  log_info "--no-collect : collecte sautée, données de ${RAW_DIR}/ réutilisées"
}

# =============================================================================
# PROGRAMME PRINCIPAL
# =============================================================================
main() {
  local start_time
  start_time=$(date +%s)

  log_step "DÉMARRAGE DU PIPELINE SNCF"
  log_info "Racine du projet : ${PROJECT_ROOT}"

  # --- Étape 0 : environnement Python (venv + bibliothèques) ---
  preparer_environnement

  # --- Droits d'accès du projet ---
  securiser_droits

  # --- Port du dashboard (vérifié tout de suite) ---
  verifier_port

  # --- Étape 1 : collecte (Bash) ---
  if (( COLLECTE == 0 )); then
    if (( FORCER_CARTE == 1 )); then
      log_warn "--maj-carte ignorée : elle n'a pas d'effet avec --no-collect."
    fi
    verifier_donnees_brutes
  elif ! bash "${PROJECT_ROOT}/scripts/collect.sh"; then
    log_error "Étape 1 (collecte) en échec : arrêt du pipeline."
    exit 1
  fi

  # --- Étape 2 : prétraitement (Python) ---
  if ! "$PYTHON_BIN" "${PROJECT_ROOT}/src/preprocess.py"; then
    log_error "Étape 2 (prétraitement) en échec : arrêt du pipeline."
    exit 1
  fi

  # --- Étape 2 bis : données de la carte (Python) ---
  # Facultative : en cas d'échec, le dashboard s'ouvre quand même.
  if ! "$PYTHON_BIN" "${PROJECT_ROOT}/src/preparer_carte.py"; then
    log_warn "Étape 2 bis (carte) en échec : la page Carte garde ses données précédentes (ou reste vide)."
  fi

  log_step "DONNÉES PRÊTES EN $(( $(date +%s) - start_time )) SECONDES"
  log_info "Journal complet : ${LOG_FILE#"$PROJECT_ROOT"/}"

  # --- Étape 3 : dashboard Streamlit (Python) ---
  if ! "$PYTHON_BIN" -c "import streamlit" >/dev/null 2>&1; then
    log_error "Streamlit introuvable. Activez le venv puis : pip install -r requirements.txt"
    exit 1
  fi
  log_step "ÉTAPE 3 : DASHBOARD"
  if [[ "$SANS_NAVIGATEUR" == "true" ]]; then
    log_info "Dashboard sur http://localhost:${PORT_HOTE:-$STREAMLIT_PORT} (Ctrl+C pour arrêter)."
  else
    log_info "Ouverture du navigateur sur http://localhost:${STREAMLIT_PORT} (Ctrl+C pour arrêter)."
    log_info "S'il ne s'ouvre pas tout seul, copiez cette adresse dans votre navigateur."
  fi
  # exec : Streamlit remplace ce script ; Ctrl+C l'arrête proprement.
  # --server.headless false : Streamlit ouvre le navigateur (true dans Docker).
  # --server.showEmailPrompt false : pas de question (e-mail) au premier lancement.
  # --server.address : localhost en local (cet ordinateur seulement), 0.0.0.0 dans Docker.
  cd "$PROJECT_ROOT"
  exec "$PYTHON_BIN" -m streamlit run "${PROJECT_ROOT}/app/app.py" \
       --server.port "$STREAMLIT_PORT" \
       --server.address "$ADRESSE_ECOUTE" \
       --server.headless "$SANS_NAVIGATEUR" \
       --server.showEmailPrompt false \
       --browser.gatherUsageStats false \
       ${ADRESSE_AFFICHEE[@]+"${ADRESSE_AFFICHEE[@]}"}
}

main
