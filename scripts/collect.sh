#!/usr/bin/env bash
# =============================================================================
# collect.sh — ÉTAPE 1 du pipeline : collecte des données brutes SNCF
#
# Pour chaque jeu de données listé dans config/config.env :
#   1. appelle l'API SNCF Open Data (endpoint /exports/json) avec curl
#   2. vérifie : code retour de curl, code HTTP, fichier non vide,
#      JSON valide, au moins 1 enregistrement
#   3. enregistre la réponse TELLE QUELLE dans data/raw/<dataset_id>.json
#
# Usage : bash scripts/collect.sh   (normalement appelé par run.sh)
# =============================================================================
set -euo pipefail

# --- Localisation du projet (aucun chemin en dur) ----------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
CONFIG_FILE="${PROJECT_ROOT}/config/config.env"
LOG_TAG="collect"

# --- Chargement des fonctions de log ------------------------------------------
# shellcheck source=utils.sh
source "${SCRIPT_DIR}/utils.sh"

# =============================================================================
# FONCTIONS
# =============================================================================

# Charge config/config.env ; arrête le script si le fichier est absent.
load_config() {
  if [[ ! -f "$CONFIG_FILE" ]]; then
    log_error "Fichier de configuration introuvable : ${CONFIG_FILE}"
    exit 1
  fi
  # shellcheck source=../config/config.env
  source "$CONFIG_FILE"
  RAW_PATH="${PROJECT_ROOT}/${RAW_DIR}"
}

# Crée les dossiers nécessaires et définit le fichier de log.
prepare_dirs() {
  umask 027      # tout fichier créé ensuite : 640 ; tout dossier : 750
  mkdir -p "$RAW_PATH" "${PROJECT_ROOT}/${LOG_DIR}"

  # Lancé seul (sans run.sh), le script crée son propre fichier de log.
  # Lancé par run.sh, il réutilise le LOG_FILE commun transmis par run.sh.
  if [[ -z "${LOG_FILE:-}" ]]; then
    LOG_FILE="${PROJECT_ROOT}/${LOG_DIR}/collect_$(date '+%Y%m%d_%H%M%S').log"
  fi
}

# Trouve un Python fonctionnel, celui du venv en priorité.
# Résultat stocké dans la variable PYTHON_BIN.
find_python() {
  local candidate
  for candidate in "${PROJECT_ROOT}/.venv/Scripts/python" \
                   "${PROJECT_ROOT}/.venv/bin/python" \
                   python3 \
                   python; do
    if "$candidate" -c "import sys" >/dev/null 2>&1; then
      PYTHON_BIN="$candidate"
      return 0
    fi
  done
  log_error "Aucun Python fonctionnel trouvé (venv, python3 ou python)."
  exit 1
}

# Vérifie que curl et Python sont disponibles.
check_dependencies() {
  if ! command -v curl >/dev/null 2>&1; then
    log_error "curl est introuvable. Installez-le puis relancez le pipeline."
    exit 1
  fi
  find_python
  log_info "Dépendances OK : curl + ${PYTHON_BIN#"$PROJECT_ROOT"/}"
}

# Vérifie qu'un fichier est un JSON valide (une liste d'enregistrements)
# et affiche le nombre d'enregistrements.
# Code de retour différent de 0 si le JSON est invalide.
# Le fichier est seulement LU, jamais modifié.
count_records() {
  "$PYTHON_BIN" - "$1" <<'PYEOF'
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    data = json.load(f)            # échoue si le JSON est invalide
if not isinstance(data, list):
    sys.exit(2)                    # l'export doit être une liste
sys.stdout.write(str(len(data)))   # pas de retour à la ligne (évite un \r sous Windows)
PYEOF
}

# Télécharge UN jeu de données et le vérifie. Renvoie 1 en cas d'échec.
# Usage : download_dataset "regularite-mensuelle-ter"
download_dataset() {
  local dataset_id="$1"
  local url="${API_BASE_URL}/${dataset_id}/exports/${EXPORT_FORMAT}"
  local output="${RAW_PATH}/${dataset_id}.${EXPORT_FORMAT}"
  local tmp_file http_code nb_records

  # On télécharge d'abord dans un fichier temporaire :
  # en cas d'échec, l'ancienne version valide n'est jamais écrasée.
  tmp_file="$(mktemp "${RAW_PATH}/.${dataset_id}.tmp.XXXXXX")" || return 1

  log_info "Téléchargement de '${dataset_id}'"
  log_info "  URL : ${url}"

  # --- Contrôle 1 : curl a-t-il réussi ? (réseau, DNS, délai dépassé...) ---
  if ! http_code="$(curl --silent --show-error --location \
                         --connect-timeout "$CURL_CONNECT_TIMEOUT" \
                         --max-time "$CURL_MAX_TIME" \
                         --retry "$CURL_RETRIES" \
                         --retry-delay "$CURL_RETRY_DELAY" \
                         --request GET "$url" \
                         --output "$tmp_file" \
                         --write-out '%{http_code}')"; then
    log_error "  curl a échoué (problème réseau ou délai dépassé)."
    return 1
  fi

  # --- Contrôle 2 : le serveur a-t-il répondu "200 OK" ? ---
  if [[ "$http_code" != "200" ]]; then
    log_error "  Code HTTP ${http_code} reçu (attendu : 200)."
    log_error "  Début de la réponse : $(head -c 300 "$tmp_file")"
    return 1
  fi

  # --- Contrôle 3 : le fichier reçu est-il vide ? ---
  if [[ ! -s "$tmp_file" ]]; then
    log_error "  Réponse vide."
    return 1
  fi

  # --- Contrôle 4 : est-ce un JSON valide ? ---
  if ! nb_records="$(count_records "$tmp_file" 2>/dev/null)"; then
    log_error "  Le contenu reçu n'est pas un JSON valide."
    return 1
  fi

  # --- Contrôle 5 : contient-il au moins un enregistrement ? ---
  if (( nb_records == 0 )); then
    log_error "  Le JSON ne contient aucun enregistrement."
    return 1
  fi

  # --- Tout est bon : on remplace le fichier final ---
  # L'ancienne version est en lecture seule (440) : on la rend modifiable avant de la remplacer.
  if [[ -f "$output" ]]; then
    chmod u+w "$output"
  fi
  mv -f "$tmp_file" "$output" || return 1
  chmod 440 "$output" || log_warn "  Impossible de poser les droits 440."

  log_info "  OK : ${nb_records} enregistrements, $(du -h "$output" | cut -f1) → ${RAW_DIR}/$(basename "$output")"
}

# Supprime les fichiers temporaires restants (appelée automatiquement à la fin).
cleanup() {
  if [[ -n "${RAW_PATH:-}" ]]; then
    rm -f "${RAW_PATH}"/.*.tmp.* 2>/dev/null || true
  fi
}

# =============================================================================
# PROGRAMME PRINCIPAL
# =============================================================================
main() {
  load_config
  prepare_dirs
  check_dependencies

  log_step "ÉTAPE 1 : COLLECTE (${#DATASETS[@]} jeux de données)"
  log_info "Fichier de log : ${LOG_FILE#"$PROJECT_ROOT"/}"

  local dataset_id
  for dataset_id in "${DATASETS[@]}"; do
    if ! download_dataset "$dataset_id"; then
      log_error "Collecte interrompue : échec sur '${dataset_id}'."
      exit 1
    fi
  done

  log_step "COLLECTE TERMINÉE AVEC SUCCÈS"
}

trap cleanup EXIT
main "$@"