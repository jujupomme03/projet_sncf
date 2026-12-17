"""
conftest.py — Préparation commune des tests unitaires Python (chargé par pytest).

preprocess.py écrit ses logs dans un fichier dès son import : on le redirige
vers un fichier temporaire, pour ne jamais toucher aux logs du vrai projet.
Cette variable doit être définie AVANT l'import de preprocess par les tests.
"""

import os
import tempfile
from pathlib import Path

_DOSSIER_LOGS = tempfile.mkdtemp(prefix="tests_sncf_")
os.environ["LOG_FILE"] = str(Path(_DOSSIER_LOGS) / "preprocess_tests.log")
