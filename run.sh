#!/usr/bin/env bash
# shellcheck source-path=SCRIPTDIR
# =============================================================================
# run.sh — Point d'entrée unique du pipeline SNCF (chef d'orchestre)
#
# Enchaîne les étapes du pipeline :
#   1. Collecte des données brutes  (Bash + curl)   → scripts/collect.sh
#   2. Prétraitement                (Python/pandas) → src/preprocess.py
#   2 bis. Données de la carte      (Python)        → src/preparer_carte.py
#   3. Indicateurs + dashboard      (Streamlit)     → app/app.py
#
# Usage : bash run.sh   ou   ./run.sh
# =============================================================================
set -euo pipefail
# Droits par défaut des fichiers créés (640) et dossiers (750) : moindre privilège
umask 027

# --- Localisation du projet (aucun chemin en dur) ----------------------------
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC2034  # LOG_TAG est utilisée par les fonctions de utils.sh
LOG_TAG="run"

# --- Chargement des fonctions de log et de la configuration -------------------
# shellcheck source=scripts/utils.sh
source "${PROJECT_ROOT}/scripts/utils.sh"

if [[ ! -f "${PROJECT_ROOT}/config/config.env" ]]; then
  log_error "Fichier de configuration introuvable : config/config.env"
  exit 1
fi
# shellcheck source=config/config.env
source "${PROJECT_ROOT}/config/config.env"

# Dossiers transmis aux scripts Python (ils ne lisent pas config.env eux-mêmes)
export RAW_DIR PROCESSED_DIR LOG_DIR

# --- Fichier de log unique pour toute cette exécution -------------------------
mkdir -p "${PROJECT_ROOT}/${LOG_DIR}"
LOG_FILE="${PROJECT_ROOT}/${LOG_DIR}/pipeline_$(date '+%Y%m%d_%H%M%S').log"
export LOG_FILE   # transmis aux scripts appelés : tout le monde écrit au même endroit

# =============================================================================
# PROGRAMME PRINCIPAL
# =============================================================================
main() {
  local start_time
  start_time=$(date +%s)

  log_step "DÉMARRAGE DU PIPELINE SNCF"
  log_info "Racine du projet : ${PROJECT_ROOT}"

  # --- Étape 1 : collecte (Bash) ---
  if ! bash "${PROJECT_ROOT}/scripts/collect.sh"; then
    log_error "Étape 1 (collecte) en échec : arrêt du pipeline."
    exit 1
  fi

  # --- Étape 2 : prétraitement (Python) ---
  find_python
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
  log_info "Ouvrez http://localhost:8501 dans votre navigateur (Ctrl+C pour arrêter)."
  # exec : Streamlit remplace ce script ; Ctrl+C l'arrête proprement.
  # --server.headless : pas de question interactive au premier lancement.
  # --server.address localhost : dashboard accessible depuis cet ordinateur
  #   uniquement, pas depuis les autres appareils du réseau.
  cd "$PROJECT_ROOT"
  exec "$PYTHON_BIN" -m streamlit run "${PROJECT_ROOT}/app/app.py" \
       --server.headless true --server.address localhost \
       --browser.gatherUsageStats false
}

main "$@"