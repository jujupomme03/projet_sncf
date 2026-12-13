#!/usr/bin/env bash
# =============================================================================
# test_scripts.sh — Tests des scripts shell du pipeline (run.sh, collect.sh)
#
# Vérifie surtout les cas d'ERREUR : le pipeline doit s'arrêter proprement,
# avec le bon code retour, sans jamais écraser une donnée valide.
#
# - Chaque test travaille sur une COPIE du projet (dossier temporaire) :
#   les données, les logs et les droits du vrai projet ne sont jamais touchés.
# - curl est remplacé par un faux curl (tests/faux_curl.sh) qui simule les
#   pannes : tests rapides, reproductibles, sans dépendre de l'API SNCF.
#
# Référence : dans l'image Docker du projet (image figée) :
#   docker compose run --rm --no-deps --entrypoint bash dashboard tests/test_scripts.sh
# En local (Linux / WSL) : bash tests/test_scripts.sh
#
# Code retour : 0 si tous les tests passent, 1 sinon.
# =============================================================================
set -uo pipefail   # pas de -e : un test en échec ne doit pas empêcher les suivants

SOURCE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_BASE="$(mktemp -d)"
trap 'chmod -R u+w "$TMP_BASE" 2>/dev/null; rm -rf "$TMP_BASE"' EXIT

# Faux curl placé en tête du PATH (copié hors du projet, rendu exécutable)
FAUX_BIN="${TMP_BASE}/bin"
mkdir -p "$FAUX_BIN"
cp "${SOURCE_ROOT}/tests/faux_curl.sh" "${FAUX_BIN}/curl"
chmod 700 "${FAUX_BIN}/curl"

PORT_TEST=8597           # port libre utilisé par les tests de run.sh
TIMEOUT=120              # garde-fou : aucun test ne doit lancer le dashboard
NB_OK=0 NB_ECHEC=0 NB_SAUTE=0

# --- Affichage ---------------------------------------------------------------
ok()     { NB_OK=$((NB_OK + 1));       printf '  [ OK    ] %s\n' "$1"; }
echec()  { NB_ECHEC=$((NB_ECHEC + 1)); printf '  [ ÉCHEC ] %s\n' "$1"; [[ -n "${2:-}" ]] && printf '            %s\n' "$2"; }
saute()  { NB_SAUTE=$((NB_SAUTE + 1)); printf '  [ SAUTÉ ] %s\n' "$1"; }
titre()  { printf '\n%s\n' "$1"; }

# Vérifie une condition : verifier "description" commande...
verifier() {
  local description="$1"; shift
  if "$@"; then ok "$description"; else echec "$description"; fi
}

# --- Outils ------------------------------------------------------------------
# Copie fraîche du projet, sans données, logs, venv ni historique Git.
nouveau_projet() {
  local dest
  dest="$(mktemp -d "${TMP_BASE}/projet.XXXXXX")"
  tar -C "$SOURCE_ROOT" \
      --exclude=./.git --exclude=./.venv --exclude=./data --exclude=./logs \
      -cf - . | tar -C "$dest" -xf -
  mkdir -p "${dest}/data/raw" "${dest}/data/processed" "${dest}/logs"
  echo "$dest"
}

# Lance collect.sh avec le faux curl. Sortie (stdout + stderr) dans $SORTIE.
# Usage : lancer_collecte <projet> [VAR=valeur ...]
lancer_collecte() {
  local projet="$1"; shift
  SORTIE="${TMP_BASE}/sortie.txt"
  env PATH="${FAUX_BIN}:${PATH}" "$@" timeout "$TIMEOUT" bash "${projet}/scripts/collect.sh" >"$SORTIE" 2>&1
}

# Lance run.sh (mode IN_DOCKER : pas de création de venv). Sortie dans $SORTIE.
lancer_run() {
  local projet="$1"; shift
  SORTIE="${TMP_BASE}/sortie.txt"
  env PATH="${FAUX_BIN}:${PATH}" IN_DOCKER=1 STREAMLIT_PORT="$PORT_TEST" \
      timeout "$TIMEOUT" bash "${projet}/run.sh" "$@" >"$SORTIE" 2>&1
}

sortie_contient() { grep -qF -- "$1" "$SORTIE"; }
droits()          { stat -c '%a' "$1"; }
empreinte()       { sha256sum "$1" | cut -d' ' -f1; }
aucun_temporaire(){ ! find "$1/data/raw" -name '.*.tmp.*' | grep -q .; }

JEUX=(regularite-mensuelle-ter regularite-mensuelle-intercites regularite-mensuelle-tgv-aqst)

# =============================================================================
titre "1. Syntaxe des scripts (bash -n)"
# =============================================================================
for script in run.sh scripts/collect.sh scripts/utils.sh tests/test_scripts.sh tests/faux_curl.sh; do
  verifier "${script}" bash -n "${SOURCE_ROOT}/${script}"
done

# =============================================================================
titre "2. Options de run.sh"
# =============================================================================
P="$(nouveau_projet)"
lancer_run "$P" --help;          code=$?
verifier "--help : code retour 0 et aide affichée" test "$code" -eq 0 -a -n "$(grep -l 'Usage' "$SORTIE")"
lancer_run "$P" --option-bidon;  code=$?
verifier "option inconnue : code retour 2 (arrêt avant toute action)" test "$code" -eq 2
verifier "option inconnue : aucun log créé (rien n'a été lancé)" test -z "$(ls -A "${P}/logs")"

# =============================================================================
titre "3. Collecte nominale"
# =============================================================================
P_REF="$(nouveau_projet)"
lancer_collecte "$P_REF"; code=$?
verifier "code retour 0" test "$code" -eq 0
for jeu in "${JEUX[@]}"; do
  verifier "${jeu}.json présent, droits 440" test "$(droits "${P_REF}/data/raw/${jeu}.json" 2>/dev/null)" = "440"
done
verifier "métadonnées présentes (3 fichiers)" test "$(find "${P_REF}/data/raw/metadata" -name '*.json' | wc -l)" -eq 3
verifier "aucun fichier temporaire restant" aucun_temporaire "$P_REF"

# =============================================================================
titre "4. Les 5 contrôles de la collecte : arrêt, ancienne version conservée"
# =============================================================================
# On part d'une collecte réussie, puis chaque panne doit : arrêter la collecte
# (code ≠ 0), afficher la bonne raison, laisser le fichier précédent intact.
FICHIER_TER="${P_REF}/data/raw/regularite-mensuelle-ter.json"
EMPREINTE_TER="$(empreinte "$FICHIER_TER")"

declare -A MESSAGES=(
  [reseau]="curl a échoué"
  [http500]="Code HTTP 500"
  [vide]="Réponse vide"
  [invalide]="pas un JSON valide"
  [liste_vide]="aucun enregistrement"
)
for mode in reseau http500 vide invalide liste_vide; do
  lancer_collecte "$P_REF" FAUX_CURL_MODE="$mode" COLLECTE_PARALLELE=0; code=$?
  if (( code != 0 )) && sortie_contient "${MESSAGES[$mode]}" \
     && [[ "$(empreinte "$FICHIER_TER")" == "$EMPREINTE_TER" ]] \
     && [[ "$(droits "$FICHIER_TER")" == "440" ]] && aucun_temporaire "$P_REF"; then
    ok "${mode} : arrêt (code ${code}), « ${MESSAGES[$mode]} », fichier précédent intact (440)"
  else
    echec "${mode} : comportement inattendu (code ${code})" "$(tail -n 3 "$SORTIE" | tr '\n' ' ')"
  fi
done

# =============================================================================
titre "5. Échec d'un seul jeu"
# =============================================================================
# Parallèle : le TGV échoue → arrêt, mais les jeux réussis sont enregistrés.
P="$(nouveau_projet)"
lancer_collecte "$P" FAUX_CURL_MODE=reseau FAUX_CURL_CIBLE=tgv COLLECTE_PARALLELE=1; code=$?
verifier "parallèle : code retour ≠ 0" test "$code" -ne 0
verifier "parallèle : échec du TGV signalé" sortie_contient "Échec sur 'regularite-mensuelle-tgv-aqst'"
verifier "parallèle : TER et Intercités enregistrés, TGV absent" \
  test -s "${P}/data/raw/regularite-mensuelle-ter.json" -a -s "${P}/data/raw/regularite-mensuelle-intercites.json" \
       -a ! -e "${P}/data/raw/regularite-mensuelle-tgv-aqst.json"

# Séquentiel : le TER (premier jeu) échoue → arrêt immédiat, rien d'autre téléchargé.
P="$(nouveau_projet)"
lancer_collecte "$P" FAUX_CURL_MODE=reseau FAUX_CURL_CIBLE=ter COLLECTE_PARALLELE=0; code=$?
verifier "séquentiel : code retour ≠ 0" test "$code" -ne 0
verifier "séquentiel : arrêt au premier échec (aucun autre jeu téléchargé)" \
  test -z "$(find "${P}/data/raw" -maxdepth 1 -name '*.json')"

# =============================================================================
titre "6. run.sh : arrêts propres et droits d'accès"
# =============================================================================
P="$(nouveau_projet)"
chmod 755 "${P}/scripts/collect.sh"; chmod 666 "${P}/config/config.env"   # droits « abîmés »
lancer_run "$P" --no-collect; code=$?
verifier "--no-collect sans données : code retour 1" test "$code" -eq 1
verifier "--no-collect sans données : raison affichée" sortie_contient "données brutes absentes"
verifier "droits rétablis : run.sh 750"                 test "$(droits "${P}/run.sh")" = "750"
verifier "droits rétablis : scripts/collect.sh 640"     test "$(droits "${P}/scripts/collect.sh")" = "640"
verifier "droits rétablis : config/config.env 640"      test "$(droits "${P}/config/config.env")" = "640"
verifier "droits rétablis : dossiers 750"               test "$(droits "${P}/scripts")" = "750"

# Port déjà occupé : arrêt AVANT la collecte.
PYTHON="$(command -v python3 || command -v python)"
"$PYTHON" -c "
import socket, time
s = socket.socket(); s.bind(('0.0.0.0', ${PORT_TEST})); s.listen(); time.sleep(30)" &
PID_PORT=$!
sleep 1
P="$(nouveau_projet)"
lancer_run "$P"; code=$?
kill "$PID_PORT" 2>/dev/null; wait "$PID_PORT" 2>/dev/null
verifier "port occupé : code retour 1" test "$code" -eq 1
verifier "port occupé : raison affichée" sortie_contient "déjà utilisé"
verifier "port occupé : arrêt avant la collecte (aucune donnée téléchargée)" \
  test -z "$(find "${P}/data/raw" -name '*.json')"

# Prétraitement en échec : run.sh doit s'arrêter et ne pas lancer le dashboard.
if "$PYTHON" -c "import pandas" 2>/dev/null; then
  P="$(nouveau_projet)"
  mkdir -p "${P}/data/raw/metadata"
  for jeu in "${JEUX[@]}"; do
    printf '[{"colonne_inattendue": 1}]' > "${P}/data/raw/${jeu}.json"   # JSON valide, colonnes absentes
  done
  lancer_run "$P" --no-collect; code=$?
  verifier "prétraitement en échec : code retour 1 (et non 124 = dashboard lancé)" test "$code" -eq 1
  verifier "prétraitement en échec : étape signalée" sortie_contient "Étape 2 (prétraitement) en échec"
  verifier "prétraitement en échec : dashboard non lancé" bash -c "! grep -q 'ÉTAPE 3' '$SORTIE'"
else
  saute "prétraitement en échec (pandas absent : lancer les tests dans l'image Docker)"
fi

# =============================================================================
printf '\n========================================\n'
printf 'Résultat : %d OK, %d ÉCHEC, %d SAUTÉ\n' "$NB_OK" "$NB_ECHEC" "$NB_SAUTE"
(( NB_ECHEC == 0 ))
