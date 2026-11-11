#!/usr/bin/env bash
# shellcheck source-path=SCRIPTDIR
# =============================================================================
# run.sh — Point d'entrée unique du pipeline SNCF (chef d'orchestre)
#
# Enchaîne les étapes du pipeline :
#   1. Collecte des données brutes  (Bash + curl)   → scripts/collect.sh
#   2. Prétraitement                (Python/pandas) → src/preprocess.py
#   3. Indicateurs + dashboard      (Streamlit)     → à venir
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

  # --- Étape 3 : indicateurs + dashboard Streamlit — à venir ---

  log_step "PIPELINE TERMINÉ EN $(( $(date +%s) - start_time )) SECONDES"
  log_info "Journal complet : ${LOG_FILE#"$PROJECT_ROOT"/}"
}

main "$@"