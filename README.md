# Pipeline de données SNCF — Régularité des trains

Pipeline automatisé sur les données ouvertes de la SNCF : collecte (Bash + curl),
prétraitement (Python / pandas), puis tableau de bord interactif (Streamlit) sur la
régularité mensuelle des **TGV**, des **Intercités** et des **TER**.

Projet du M2 MOSEF (Ingénierie de code), réalisé par Justine (`jujupomme03`) et Romain (`Hayilat4`).

---

## Prérequis

- **Bash** (sous Windows : Git Bash), **curl**, **Python 3.12 ou plus récent**
- ou bien seulement **Docker** (voir plus bas)

## Lancement

```bash
bash run.sh        # ou : chmod +x run.sh && ./run.sh
```

Une seule commande fait tout : création de l'environnement virtuel `.venv` et
installation des bibliothèques (la première fois uniquement), collecte,
prétraitement, puis ouverture du dashboard dans le navigateur sur
**http://localhost:8501**. `Ctrl + C` pour l'arrêter.

| Option | Effet |
|---|---|
| `--no-collect` | Ne retélécharge pas les données (réutilise `data/raw/`) |
| `--maj-carte` | Retélécharge aussi les référentiels de la carte (par défaut : seulement s'ils manquent) |
| `-h`, `--help` | Affiche l'aide |

Autre port : `STREAMLIT_PORT=8502 ./run.sh`. Si le port est déjà pris, le pipeline
s'arrête dès le début avec un message clair.

> Désactiver la traduction automatique du navigateur sur le dashboard : elle
> traduit par exemple « TER » en « TROIS ».

## Lancement avec Docker

Docker (Docker Desktop sous Windows / macOS) doit être lancé. Depuis le dossier du projet :

```bash
docker compose up --build      # Ctrl + C pour arrêter
```

Dashboard sur **http://localhost:8501**. Les données sont gardées entre deux
lancements (volumes Docker).

| Commande | Effet |
|---|---|
| `docker compose up --build -d` | Lance en arrière-plan |
| `docker compose logs -f` | Suit les logs (mode arrière-plan) |
| `docker compose down` | Arrête et supprime le conteneur (données gardées) |
| `docker compose down -v` | Efface tout, données comprises |

Autre port : `STREAMLIT_PORT=8502 docker compose up --build` (Bash) ou
`$env:STREAMLIT_PORT=8502; docker compose up --build` (PowerShell).

---

## Le pipeline

```
 run.sh  (chef d'orchestre : un seul fichier de log, arrêt propre en cas d'erreur)
   │
   ├─ 0.     environnement Python    venv + requirements.txt (si modifié)
   ├─ 1.     scripts/collect.sh      Bash + curl   API SNCF Open Data  →  data/raw/
   ├─ 2.     src/preprocess.py       pandas        nettoyage, indicateurs →  data/processed/
   ├─ 2 bis. src/preparer_carte.py   Python        tracés des liaisons sur le réseau ferré
   └─ 3.     app/app.py              Streamlit     dashboard
```

Environ 30 secondes au premier lancement, moins de 10 ensuite.

**Pages du dashboard** : Synthèse du mois, Données (tableau filtrable), Dynamique
(tendance et saisonnalité), Carte (liaisons TGV / Intercités et régions TER),
Détails TGV (causes et durée des retards), Glossaire et méthodologie. La barre
latérale indique si chaque jeu de données est à jour, en retard ou interrompu.

**Règle de calcul** : on ne fait jamais la moyenne de taux. On additionne les
trains, puis on recalcule les taux. Une liaison de moins de 50 trains prévus dans
le mois n'est pas classée.

---

## Configuration

Tous les paramètres sont dans `config/config.env` : URL de l'API, jeux de données,
dossiers, délais de curl, port du dashboard, seuils d'alerte et de classement.
Aucun chemin, URL ni seuil n'est écrit en dur dans le code.

## Robustesse et sécurité

- **Erreurs** : `set -euo pipefail` ; chaque téléchargement est contrôlé (code curl,
  HTTP 200, fichier non vide, JSON valide, au moins un enregistrement). Une collecte
  ratée n'écrase jamais l'ancienne version valide.
- **Logs** : `logs/pipeline_AAAAMMJJ_HHMMSS.log`, même format pour Bash et Python.
- **Droits d'accès**, posés par `run.sh` à chaque lancement : dossiers en `750`,
  `run.sh` en `750` (seul fichier exécutable), tous les autres fichiers en `640`, y compris
  `scripts/collect.sh` et `scripts/utils.sh` : `run.sh` lance le premier avec `bash` et
  charge le second avec `source`, ils n'ont donc pas besoin du droit d'exécution.
  Données brutes en `440` (lecture seule). Aucun accès pour les « autres ».
  Sous Windows, seul l'attribut lecture seule s'applique (limite de NTFS).
- **Réseau** : le dashboard n'écoute que sur `localhost` (Docker : port publié sur `127.0.0.1`).
- **Docker** : utilisateur non-root, aucune capacité système, healthcheck.

## Tests

**Tests unitaires** (pytest) : chaque fonction de calcul est testée seule, sur un petit
tableau écrit à la main, sans API, sans réseau et sans fichier de `data/`.

```bash
.venv/Scripts/python -m pip install -r requirements-dev.txt   # une seule fois (Linux / macOS : .venv/bin/python)
.venv/Scripts/python -m pytest
```

Dans l'image Docker (pytest n'y est pas installé par défaut : l'image reste légère) :

```bash
docker compose run --rm --no-deps --entrypoint sh dashboard -c "pip install --user -q -r requirements-dev.txt && python -m pytest"
```

- `tests/test_preprocess.py` : prétraitement (format commun, nettoyage, retrait des
  liaisons internationales, taux, catégories de fiabilité, retards TGV, contrôles finaux) ;
- `tests/test_donnees.py` : calculs du dashboard (agrégation sans moyenne de taux,
  lissage sur 12 mois, causes et durées des retards, état d'alimentation), classes
  de la carte et formatage à la française.

**Tests des scripts shell** (`tests/test_scripts.sh`) : ils lancent `run.sh` et
`collect.sh` sur une copie du projet, avec un faux `curl` qui simule les pannes de l'API.

```bash
docker compose run --rm --no-deps --entrypoint bash dashboard tests/test_scripts.sh
```

## Structure du projet

```
projet_sncf/
├── run.sh                 point d'entrée unique
├── config/config.env      configuration
├── scripts/               collect.sh (collecte), utils.sh (logs, Python)
├── src/                   preprocess.py, preparer_carte.py
├── app/                   dashboard : app.py, donnees.py, composants.py, carte.py, vues/
├── tests/                 tests unitaires (pytest) et tests des scripts shell
├── data/raw/, data/processed/, logs/   générés (non versionnés)
├── requirements.txt       bibliothèques, versions figées (requirements-dev.txt : + pytest)
└── Dockerfile, docker-compose.yml, .dockerignore
```

---

## Sources et licences

| Données | Producteur | Licence |
|---|---|---|
| Régularité TER, Intercités, TGV ; réseau ferré ; gares | SNCF et SNCF Réseau, via [SNCF Open Data](https://data.sncf.com) | ODbL |
| Contours des régions | IGN, INSEE, via [Opendatasoft](https://public.opendatasoft.com/explore/dataset/georef-france-region/) | Licence Ouverte 2.0 |
| Fond de carte | © OpenStreetMap contributors, © CARTO | ODbL / conditions CARTO |

Projet étudiant, sans lien officiel avec la SNCF.
