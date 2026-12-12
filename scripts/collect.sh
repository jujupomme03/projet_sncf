#!/usr/bin/env bash
# =============================================================================
# collect.sh — ÉTAPE 1 du pipeline : collecte des données brutes SNCF
#
# Pour chaque jeu de données listé dans config/config.env :
#   1. appelle l'API SNCF Open Data (endpoint /exports/json) avec curl
#   2. vérifie : code retour de curl, code HTTP, fichier non vide,
#      JSON valide, au moins 1 enregistrement
#   3. enregistre la réponse TELLE QUELLE dans data/raw/<dataset_id>.json
#   4. télécharge aussi ses métadonnées (date de mise à jour par la SNCF)
#      dans data/raw/metadata/<dataset_id>.json. Un échec à cette étape
#      donne un simple avertissement, sans arrêter la collecte.
# Avec COLLECTE_PARALLELE=1 (config.env), ces jeux sont téléchargés en même
# temps (un job par jeu) ; avec 0, l'un après l'autre.
#
# Puis les jeux de données de la carte (CARTE_DATASETS : réseau ferré, gares ;
# REGIONS_DATASET : contours des régions), mêmes contrôles. Un échec donne un
# avertissement : la carte garde alors les fichiers de la collecte précédente.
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
  METADATA_PATH="${PROJECT_ROOT}/${METADATA_DIR}"
}

# Crée les dossiers nécessaires et définit le fichier de log.
prepare_dirs() {
  umask 027      # tout fichier créé ensuite : 640 ; tout dossier : 750
  mkdir -p "$RAW_PATH" "$METADATA_PATH" "${PROJECT_ROOT}/${LOG_DIR}"

  # Lancé seul (sans run.sh), le script crée son propre fichier de log.
  # Lancé par run.sh, il réutilise le LOG_FILE commun transmis par run.sh.
  if [[ -z "${LOG_FILE:-}" ]]; then
    LOG_FILE="${PROJECT_ROOT}/${LOG_DIR}/collect_$(date '+%Y%m%d_%H%M%S').log"
  fi
}

# Vérifie que curl et Python sont disponibles (find_python vient de utils.sh).
check_dependencies() {
  if ! command -v curl >/dev/null 2>&1; then
    log_error "curl est introuvable. Installez-le puis relancez le pipeline."
    exit 1
  fi
  find_python
  log_info "Dépendances OK : curl + ${PYTHON_BIN#"$PROJECT_ROOT"/}"
}

# Validateur des données : le fichier doit être une liste JSON non vide.
# Écrit le nombre d'enregistrements (si OK) ou la raison du refus (code ≠ 0).
# Le fichier est seulement LU, jamais modifié.
count_records() {
  "$PYTHON_BIN" - "$1" <<'PYEOF'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
except ValueError:                 # JSON invalide ou encodage illisible
    sys.stdout.write("le contenu reçu n'est pas un JSON valide")
    sys.exit(1)
if not isinstance(data, list):
    sys.stdout.write("le JSON n'est pas une liste d'enregistrements")
    sys.exit(1)
if not data:
    sys.stdout.write("le JSON ne contient aucun enregistrement")
    sys.exit(1)
sys.stdout.write(str(len(data)))   # pas de retour à la ligne (évite un \r sous Windows)
PYEOF
}

# Validateur des métadonnées : le fichier doit contenir la date de dernière
# modification du jeu par la SNCF (champ metas.default.modified).
# Écrit cette date (si OK) ou la raison du refus (code ≠ 0).
# Le fichier est seulement LU, jamais modifié.
check_metadata() {
  "$PYTHON_BIN" - "$1" <<'PYEOF'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
except ValueError:
    sys.stdout.write("le contenu reçu n'est pas un JSON valide")
    sys.exit(1)
modified = None
if isinstance(data, dict):
    modified = data.get("metas", {}).get("default", {}).get("modified")
if not modified:
    sys.stdout.write("date de dernière modification (metas.default.modified) absente")
    sys.exit(1)
sys.stdout.write(modified)
PYEOF
}


# Télécharge une URL dans un fichier et la vérifie (5 contrôles).
# Usage : fetch_json <url> <fichier_final> <validateur>
#   validateur : fonction qui reçoit le fichier téléchargé, écrit un résumé
#   (ex. nombre d'enregistrements) et renvoie un code ≠ 0 si le contenu est refusé.
# Le résumé est placé dans la variable FETCH_SUMMARY. Renvoie 1 en cas d'échec.
fetch_json() {
  local url="$1" output="$2" validator="$3"
  local tmp_file http_code

  FETCH_SUMMARY=""
  log_info "  URL : ${url}"

  # On télécharge d'abord dans un fichier temporaire, à côté du fichier final :
  # en cas d'échec, l'ancienne version valide n'est jamais écrasée.
  tmp_file="$(mktemp "$(dirname "$output")/.$(basename "$output").tmp.XXXXXX")" || return 1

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

  # --- Contrôles 4 et 5 : le contenu est-il valide ? (délégués au validateur) ---
  if ! FETCH_SUMMARY="$("$validator" "$tmp_file" 2>/dev/null)"; then
    log_error "  Contenu refusé : ${FETCH_SUMMARY:-fichier illisible}."
    return 1
  fi

  # --- Tout est bon : on remplace le fichier final ---
  # L'ancienne version est en lecture seule (440) : on la rend modifiable avant de la remplacer.
  if [[ -f "$output" ]]; then
    chmod u+w "$output"
  fi
  mv -f "$tmp_file" "$output" || return 1
  chmod 440 "$output" || log_warn "  Impossible de poser les droits 440."
}

# Télécharge UN jeu de données et le vérifie. Renvoie 1 en cas d'échec.
# Usage : download_dataset "regularite-mensuelle-ter"
download_dataset() {
  local dataset_id="$1"
  local output="${RAW_PATH}/${dataset_id}.${EXPORT_FORMAT}"

  log_info "Téléchargement de '${dataset_id}'"
  fetch_json "${API_BASE_URL}/${dataset_id}/exports/${EXPORT_FORMAT}" "$output" count_records || return 1
  log_info "  OK : ${FETCH_SUMMARY} enregistrements, $(du -h "$output" | cut -f1) → ${RAW_DIR}/$(basename "$output")"
}

# Télécharge les métadonnées d'un jeu (dont sa date de dernière modification
# par la SNCF). Renvoie 1 en cas d'échec.
# Usage : download_metadata "regularite-mensuelle-ter"
download_metadata() {
  local dataset_id="$1"
  local output="${METADATA_PATH}/${dataset_id}.json"

  log_info "Métadonnées de '${dataset_id}'"
  fetch_json "${API_BASE_URL}/${dataset_id}" "$output" check_metadata || return 1
  log_info "  OK : modifié par la SNCF le ${FETCH_SUMMARY%%T*} → ${METADATA_DIR}/$(basename "$output")"
}

# Télécharge un jeu de régularité puis ses métadonnées. Renvoie 1 si le jeu
# lui-même échoue ; un échec des métadonnées ne donne qu'un avertissement.
# Usage : collecter_jeu "regularite-mensuelle-ter"
collecter_jeu() {
  local dataset_id="$1"
  download_dataset "$dataset_id" || return 1
  # Les métadonnées sont un complément : un échec ne bloque pas le pipeline.
  if ! download_metadata "$dataset_id"; then
    log_warn "  Métadonnées non mises à jour pour '${dataset_id}' : la date SNCF affichée sera celle de la dernière collecte réussie (ou « inconnue »)."
  fi
}

# Nom court d'un jeu, affiché dans les logs de la collecte parallèle.
libelle_jeu() {
  case "$1" in
    *intercites*) echo "Intercités" ;;
    *tgv*)        echo "TGV" ;;
    *ter*)        echo "TER" ;;
    *)            echo "$1" ;;
  esac
}

# Collecte séquentielle (COLLECTE_PARALLELE=0) : un jeu après l'autre,
# arrêt au premier échec.
collecter_en_sequence() {
  local dataset_id
  for dataset_id in "${DATASETS[@]}"; do
    if ! collecter_jeu "$dataset_id"; then
      log_error "Collecte interrompue : échec sur '${dataset_id}'."
      return 1
    fi
  done
}

# Recopie la sortie du job n° $1 : terminal (logs + messages de curl), puis log principal.
recopier_logs_job() {
  if [[ -s "${DOSSIER_JOBS}/$1.err" ]]; then cat "${DOSSIER_JOBS}/$1.err" >&2; fi
  # shellcheck disable=SC2031  # LOG_FILE du script principal (inchangé par les jobs)
  if [[ -s "${DOSSIER_JOBS}/$1.log" ]]; then cat "${DOSSIER_JOBS}/$1.log" >> "$LOG_FILE"; fi
  JOBS_RECOPIES=$(( $1 + 1 ))
}

# Collecte parallèle (COLLECTE_PARALLELE=1) : un job en arrière-plan par jeu.
#  - Chaque job écrit ses logs dans un fichier à part (DOSSIER_JOBS), avec le nom
#    du jeu dans chaque ligne ; ils sont recopiés d'un bloc dans le log principal
#    (et le terminal) quand le job se termine : les lignes ne se mélangent pas.
#  - Le code retour de chaque job est lu avec « wait <pid> », un job après l'autre.
#  - Si au moins un jeu échoue, la fonction renvoie 1 (le pipeline s'arrête).
#    Les jeux réussis sont tout de même enregistrés, comme en séquentiel.
collecter_en_parallele() {
  local i code
  JOBS_RECOPIES=0
  local echecs=()

  DOSSIER_JOBS="$(mktemp -d "${PROJECT_ROOT}/${LOG_DIR}/.collecte.XXXXXX")" || {
    log_error "Impossible de créer le dossier temporaire des logs de la collecte."
    return 1
  }
  log_info "Téléchargement en parallèle des ${#DATASETS[@]} jeux (COLLECTE_PARALLELE=1) : les logs de chaque jeu s'affichent d'un bloc quand il est terminé"

  # set -m : chaque job a son propre groupe de processus. En cas d'arrêt
  # (Ctrl+C, erreur), cleanup arrête tout le groupe, curl compris : aucun
  # téléchargement ne continue en arrière-plan après la fin du script.
  set -m
  for i in "${!DATASETS[@]}"; do
    (
      # shellcheck disable=SC2030  # voulu : LOG_FILE propre au job (sous-shell)
      LOG_TAG="${LOG_TAG}:$(libelle_jeu "${DATASETS[$i]}")"
      LOG_FILE="${DOSSIER_JOBS}/${i}.log"
      collecter_jeu "${DATASETS[$i]}"
    ) 2> "${DOSSIER_JOBS}/${i}.err" &
    PIDS_JOBS+=("$!")
  done
  set +m

  for i in "${!DATASETS[@]}"; do
    if wait "${PIDS_JOBS[$i]}"; then code=0; else code=$?; fi
    recopier_logs_job "$i"
    if (( code != 0 )); then
      log_error "Échec sur '${DATASETS[$i]}' ($(libelle_jeu "${DATASETS[$i]}"), code retour ${code})."
      echecs+=("'${DATASETS[$i]}'")
    fi
  done
  PIDS_JOBS=()

  if (( ${#echecs[@]} > 0 )); then
    log_error "Collecte interrompue : échec sur ${echecs[*]} (${#echecs[@]} jeu(x) sur ${#DATASETS[@]})."
    return 1
  fi
}

# Télécharge un jeu de données de la carte, en ne gardant que les colonnes utiles.
# Renvoie 1 en cas d'échec.
# Usage : download_carte_dataset <url_de_base> <dataset_id> <colonnes> [filtres]
#   filtres (facultatif) : lignes à garder, "champ:valeur" séparés par des « ; »
#   ex. "reg_area_code:FXX" ou "code_ligne:226310;type_voie:VPL"
download_carte_dataset() {
  local base_url="$1" dataset_id="$2" colonnes="$3" reste="${4:-}"
  local output="${RAW_PATH}/${dataset_id}.${EXPORT_FORMAT}"
  local url="${base_url}/${dataset_id}/exports/${EXPORT_FORMAT}?select=${colonnes}"
  local filtre
  while [[ -n "$reste" ]]; do          # un paramètre refine= par filtre
    filtre="${reste%%;*}"
    url="${url}&refine=${filtre}"
    if [[ "$reste" == *";"* ]]; then reste="${reste#*;}"; else reste=""; fi
  done

  # Référentiel déjà présent : on ne le retélécharge que si --maj-carte (FORCER_CARTE=1).
  if [[ -s "$output" && "${FORCER_CARTE:-0}" != "1" ]]; then
    log_info "'${dataset_id}' (carte) déjà présent, non retéléchargé (--maj-carte pour le mettre à jour)"
    return 0
  fi

  log_info "Téléchargement de '${dataset_id}' (carte)"
  fetch_json "$url" "$output" count_records || return 1
  log_info "  OK : ${FETCH_SUMMARY} enregistrements, $(du -h "$output" | cut -f1) → ${RAW_DIR}/$(basename "$output")"
}

# Télécharge tous les jeux de la carte. Un échec n'arrête pas le pipeline :
# la carte n'est qu'un complément, elle réutilisera les fichiers déjà présents.
download_carte() {
  local entree dataset_id colonnes filtres
  log_step "COLLECTE DES DONNÉES DE LA CARTE (${#CARTE_DATASETS[@]} jeux + contours des régions)"
  for entree in "${CARTE_DATASETS[@]}"; do
    IFS='|' read -r dataset_id colonnes filtres <<< "$entree"
    if ! download_carte_dataset "$API_BASE_URL" "$dataset_id" "$colonnes" "$filtres"; then
      log_warn "  Carte : '${dataset_id}' non mis à jour (la version précédente sera utilisée, si elle existe)."
    fi
  done
  if ! download_carte_dataset "$REGIONS_API_BASE_URL" "$REGIONS_DATASET" "$REGIONS_COLONNES" "$REGIONS_FILTRE"; then
    log_warn "  Carte : contours des régions non mis à jour (la version précédente sera utilisée, si elle existe)."
  fi
}


# Supprime les fichiers temporaires restants (appelée automatiquement à la fin).
# En collecte parallèle interrompue (Ctrl+C, erreur) : arrête d'abord les jobs
# encore en cours et attend leur fin, pour qu'aucun n'écrive après le ménage,
# puis recopie les logs des jobs pas encore recopiés (rien n'est perdu).
cleanup() {
  local dir pid i
  for pid in ${PIDS_JOBS[@]+"${PIDS_JOBS[@]}"}; do
    kill -TERM -- "-${pid}" 2>/dev/null || kill "$pid" 2>/dev/null || true   # tout le groupe du job
  done
  for pid in ${PIDS_JOBS[@]+"${PIDS_JOBS[@]}"}; do wait "$pid" 2>/dev/null || true; done
  if [[ -n "${DOSSIER_JOBS:-}" && -d "$DOSSIER_JOBS" ]]; then
    for (( i = JOBS_RECOPIES; i < ${#PIDS_JOBS[@]}; i++ )); do recopier_logs_job "$i"; done
  fi
  PIDS_JOBS=()
  [[ -n "${DOSSIER_JOBS:-}" ]] && rm -rf "$DOSSIER_JOBS" 2>/dev/null
  for dir in "${RAW_PATH:-}" "${METADATA_PATH:-}"; do
    [[ -n "$dir" ]] && rm -f "$dir"/.*.tmp.* 2>/dev/null
  done
  return 0
}

# Ctrl+C (INT) ou arrêt (TERM) : ménage, puis fin du script par ce même signal
# (run.sh voit ainsi que la collecte a été interrompue).
on_signal() {
  trap - EXIT
  cleanup
  trap - "$1"
  kill -"$1" $$
}

# =============================================================================
# PROGRAMME PRINCIPAL
# =============================================================================
main() {
  load_config
  prepare_dirs
  check_dependencies

  log_step "ÉTAPE 1 : COLLECTE (${#DATASETS[@]} jeux de données + métadonnées)"
  log_info "Fichier de log : ${LOG_FILE#"$PROJECT_ROOT"/}"

  # Jeux de régularité : en parallèle (par défaut) ou l'un après l'autre.
  # Les référentiels de la carte restent séquentiels (déjà sautés s'ils existent).
  if [[ "${COLLECTE_PARALLELE:-1}" == "1" ]]; then
    collecter_en_parallele || exit 1
  else
    collecter_en_sequence || exit 1
  fi

  download_carte

  log_step "COLLECTE TERMINÉE AVEC SUCCÈS"
}

PIDS_JOBS=()      # PID des téléchargements en arrière-plan (collecte parallèle)
DOSSIER_JOBS=""   # dossier temporaire de leurs logs
JOBS_RECOPIES=0   # nombre de jobs dont les logs sont déjà recopiés
trap cleanup EXIT
trap 'on_signal INT' INT
trap 'on_signal TERM' TERM
main "$@"