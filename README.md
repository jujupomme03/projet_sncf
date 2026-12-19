# Pipeline de données SNCF - Régularité des trains

Pipeline automatisé sur les données ouvertes de la SNCF : collecte (Bash + curl),
prétraitement (Python / pandas), puis tableau de bord interactif (Streamlit) sur la
régularité mensuelle des **TGV**, des **Intercités** et des **TER**.

Projet du M2 MOSEF (Ingénierie de code), réalisé par Justine (`jujupomme03`) et Romain (`Hayilat4`).

---

## Sommaire

1. [Prérequis](#prérequis)
2. [Installation et premier lancement](#installation-et-premier-lancement)
3. [Lancement avec Docker (optionnel)](#lancement-avec-docker-optionnel)
4. [Le pipeline](#le-pipeline)
5. [Robustesse et gestion des erreurs](#robustesse-et-gestion-des-erreurs)
6. [Droits d'accès](#droits-daccès)
7. [Tests](#tests)
8. [Structure du projet](#structure-du-projet)
9. [Sources et licences](#sources-et-licences)

---

## Prérequis

Deux façons de lancer le projet, au choix :

| Lancement | Il faut installer |
|---|---|
| **En local** | **Bash** (sous Windows : Git Bash), **curl**, **Python 3.12 ou plus récent** |
| **Avec Docker** | Seulement **Docker** (Docker Desktop sous Windows / macOS) |

Pour vérifier les outils en local :

```bash
bash --version
curl --version
python --version      # ou python3 --version : 3.12 ou plus récent
```

Aucune clé d'API n'est nécessaire : les données SNCF sont publiques.

## Installation et premier lancement

**1. Récupérer le projet**

```bash
git clone https://github.com/jujupomme03/projet_sncf.git
cd projet_sncf
```

**2. Lancer le pipeline**

```bash
bash run.sh                    
```

## Lancement avec Docker (optionnel)

Docker doit être démarré (sous Windows / macOS : lancer Docker Desktop et attendre
« Engine running »). Depuis le dossier du projet :

```bash
docker compose up --build      # Ctrl + C pour arrêter
```

---

## Le pipeline

```
 run.sh  (chef d'orchestre Bash : un seul fichier de log, arrêt propre en cas d'erreur)
   │
   ├─ 0.     environnement Python    venv + requirements.txt (si modifié), droits, port
   ├─ 1.     scripts/collect.sh      Bash + curl   API SNCF Open Data  →  data/raw/
   ├─ 2.     src/preprocess.py       pandas        nettoyage, indicateurs →  data/processed/
   ├─ 2 bis. src/preparer_carte.py   Python        tracés des liaisons sur le réseau ferré
   └─ 3.     app/app.py              Streamlit     dashboard
```

| Étape | Langage | Ce qu'elle fait |
|---|---|---|
| 1. Collecte | Bash, curl | Télécharge les 3 jeux de régularité (TER, Intercités, TGV) depuis l'API SNCF, et les référentiels de la carte (réseau ferré, gares : API SNCF ; contours des régions : IGN / INSEE via Opendatasoft), en JSON, sans transformation. Les référentiels ne sont téléchargés que s'ils manquent. |
| 2. Prétraitement | Python, pandas | Nettoie (types, dates, doublons, valeurs manquantes ou aberrantes), harmonise les 3 sources et calcule les indicateurs (taux, comparaisons M-1 et N-1, catégories de fiabilité). |
| 2 bis. Carte | Python | Positionne les gares et trace chaque liaison sur les voies (algorithme de Dijkstra). Étape facultative : un échec donne un avertissement, pas un arrêt. |
| 3. Dashboard | Python, Streamlit | Lit les CSV et affiche le tableau de bord. |


## Robustesse et gestion des erreurs

- **Arrêt propre** : `set -euo pipefail` dans tous les scripts Bash. Si une étape
  échoue, le pipeline s'arrête avec un message clair et ne lance pas la suivante.
- **Collecte contrôlée** : chaque fichier téléchargé passe cinq contrôles (code
  retour de curl, réponse HTTP 200, fichier non vide, JSON valide, au moins un
  enregistrement).
- **Pas de données corrompues** : chaque fichier est d'abord écrit dans un fichier
  temporaire, puis renommé. Une collecte ratée n'écrase jamais la dernière version
  valide.
- **Vérifications avant de commencer** : version de Python, port du dashboard libre,
  fichiers présents avec `--no-collect`. Une erreur est signalée tout de suite,
  avant la collecte.
- **Étape carte facultative** : si la préparation de la carte échoue, un
  avertissement est écrit et le reste du dashboard fonctionne.
- **Logs lisibles** : un fichier par exécution, `logs/pipeline_AAAAMMJJ_HHMMSS.log`,
  au même format pour Bash et Python, avec le début, la fin et le résultat de chaque
  étape.

---

## Droits d'accès

Principe du **moindre privilège** : chacun n'a que les droits dont il a besoin.
Les droits sont posés par `run.sh` à chaque lancement (`umask 027` pour les fichiers
créés ensuite) ; il n'y a rien à faire à la main.

| Élément | Droits | Pourquoi |
|---|---|---|
| Dossiers | `750` | le propriétaire travaille, le groupe consulte, les autres n'entrent pas |
| `run.sh` | `750` | seul fichier exécutable : l'unique point d'entrée |
| Autres fichiers (code, CSV, logs) | `640` | lisibles par le groupe, modifiables par le seul propriétaire |
| `data/raw/*.json` | `440` | données brutes en lecture seule, même pour le propriétaire |

- `scripts/collect.sh` et `scripts/utils.sh` sont en `640` : `run.sh` lance le
  premier avec `bash` et charge le second avec `source`, ils n'ont donc pas besoin
  du droit d'exécution.
- Aucun accès pour les « autres ».
- Les dossiers `.git` et `.venv` ne sont pas modifiés.
- Sous Windows, seul l'attribut lecture seule s'applique (limite de NTFS) : utiliser
  Docker pour avoir les droits Linux complets.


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
