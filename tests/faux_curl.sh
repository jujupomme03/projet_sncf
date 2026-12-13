#!/usr/bin/env bash
# =============================================================================
# faux_curl.sh — Remplace curl pendant les tests (tests/test_scripts.sh)
#
# Accepte les mêmes options que l'appel de collect.sh, écrit une réponse
# simulée dans le fichier --output et affiche le code HTTP (--write-out).
#
# FAUX_CURL_MODE  : ok (défaut) | reseau | http500 | vide | invalide | liste_vide
# FAUX_CURL_CIBLE : si définie, la panne ne touche que les URL qui la contiennent
#                   (ex. "tgv") ; les autres répondent normalement.
# =============================================================================
set -euo pipefail

sortie="" url=""
while (( $# )); do
  case "$1" in
    --output) sortie="$2"; shift 2 ;;
    --write-out|--connect-timeout|--max-time|--retry|--retry-delay|--request) shift 2 ;;
    http://*|https://*) url="$1"; shift ;;
    *) shift ;;
  esac
done

mode="${FAUX_CURL_MODE:-ok}"
if [[ -n "${FAUX_CURL_CIBLE:-}" && "$url" != *"${FAUX_CURL_CIBLE}"* ]]; then
  mode="ok"
fi

case "$mode" in
  reseau)     echo "curl: (6) Could not resolve host" >&2; exit 6 ;;
  http500)    printf '{"error": "internal"}' > "$sortie"; printf '500' ;;
  vide)       : > "$sortie"; printf '200' ;;
  invalide)   printf '<html>maintenance</html>' > "$sortie"; printf '200' ;;
  liste_vide) printf '[]' > "$sortie"; printf '200' ;;
  ok)
    if [[ "$url" == */exports/* ]]; then        # données : liste d'enregistrements
      printf '[{"date": "2026-01", "valeur": 1}]' > "$sortie"
    else                                        # métadonnées du jeu
      printf '{"metas": {"default": {"modified": "2026-12-01T00:00:00+00:00"}}}' > "$sortie"
    fi
    printf '200' ;;
  *) echo "faux_curl : mode inconnu '${mode}'" >&2; exit 2 ;;
esac
