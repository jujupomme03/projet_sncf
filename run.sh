#!/usr/bin/env bash
# =============================================================================
# run.sh — Point d'entrée unique du pipeline SNCF
# Usage : bash run.sh   ou   ./run.sh
# (version de test : vérifie seulement que le lancement fonctionne)
# =============================================================================
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "Pipeline lancé depuis : ${PROJECT_ROOT}"