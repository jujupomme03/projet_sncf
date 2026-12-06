#!/usr/bin/env bash
# =============================================================================
# utils.sh — Fonctions partagées par tous les scripts du pipeline
#
# Ce fichier n'est PAS exécuté directement : il est chargé avec "source"
# par run.sh et collect.sh, qui peuvent ensuite utiliser ses fonctions.
#
# Variables optionnelles (définies par le script qui charge ce fichier) :
#   LOG_TAG  : nom affiché dans chaque ligne (ex. "collect", "run")
#   LOG_FILE : chemin du fichier où écrire les logs (sinon : terminal seul)
# =============================================================================

# Écrit une ligne de log horodatée dans le terminal ET dans le fichier de log.
# Usage interne : _log "NIVEAU" "message"
_log() {
  local level="$1"
  shift
  local line
  line="$(date '+%Y-%m-%d %H:%M:%S') [${level}] [${LOG_TAG:-pipeline}] $*"

  # 1) Terminal (sortie d'erreur, pour ne pas mélanger logs et résultats)
  echo "$line" >&2

  # 2) Fichier de log, seulement si LOG_FILE est défini
  if [[ -n "${LOG_FILE:-}" ]]; then
    echo "$line" >> "$LOG_FILE"
  fi
}

# Fonctions publiques, à utiliser dans les scripts
log_info()  { _log "INFO " "$@"; }                            # information normale
log_warn()  { _log "WARN " "$@"; }                            # attention, mais on continue
log_error() { _log "ERROR" "$@"; }                            # erreur
log_step()  { _log "STEP " "========== $* =========="; }      # début / fin d'une étape

# Trouve un Python fonctionnel, celui du venv en priorité.
# Résultat stocké dans la variable PYTHON_BIN.
# Nécessite PROJECT_ROOT (défini par le script qui charge ce fichier) ;
# VENV_DIR vient de config.env (par défaut : .venv).
find_python() {
  local venv="${PROJECT_ROOT}/${VENV_DIR:-.venv}"
  local candidate
  for candidate in "${venv}/Scripts/python" \
                   "${venv}/bin/python" \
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