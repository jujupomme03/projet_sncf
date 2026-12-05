# Pipeline de données SNCF — Régularité des trains

**Les trains SNCF sont-ils de plus en plus en retard ?** Quels trains et quelles
liaisons sont les plus touchés, et pourquoi ?

Ce projet construit un pipeline complet à partir des données ouvertes de la SNCF :
collecte automatique (Bash + curl), prétraitement (Python / pandas), puis tableau
de bord interactif (Streamlit) sur la régularité mensuelle des **TGV**, des
**Intercités** et des **TER**.

Projet du M2 MOSEF (Ingénierie de code), réalisé par Justine (`jujupomme03`) et Romain (`Hayilat4`).

---

## Lancement rapide

```bash
# 1. Une seule fois : environnement virtuel et bibliothèques
python3 -m venv .venv
source .venv/bin/activate          # Windows (Git Bash) : source .venv/Scripts/activate
pip install -r requirements.txt

# 2. Tout le pipeline : collecte → prétraitement → carte → dashboard
bash run.sh
```

Le dashboard s'ouvre sur **http://localhost:8501**. `Ctrl + C` dans le terminal pour l'arrêter.

Pour relancer seulement le dashboard, sans refaire la collecte :

```bash
source .venv/bin/activate
streamlit run app/app.py
```

**Prérequis** : Bash, curl et Python 3 (testé avec Python 3.14). Sous Windows, utiliser Git Bash.

---

## Le pipeline

```
 run.sh  (chef d'orchestre : un seul fichier de log, arrêt propre en cas d'erreur)
   │
   ├─ 1.     scripts/collect.sh      Bash + curl   API SNCF Open Data  →  data/raw/
   ├─ 2.     src/preprocess.py       Python        data/raw/          →  data/processed/
   ├─ 2 bis. src/preparer_carte.py   Python        tracés de la carte →  data/processed/
   └─ 3.     app/app.py              Streamlit     dashboard sur http://localhost:8501
```

Durée totale : environ 30 secondes (surtout le téléchargement).

### Étape 1 — Collecte (`scripts/collect.sh`)

- Télécharge chaque jeu de données listé dans `config/config.env` via l'API
  Opendatasoft de la SNCF (export JSON).
- **5 contrôles** par téléchargement : code retour de curl, code HTTP 200, fichier
  non vide, JSON valide, au moins un enregistrement.
- Téléchargement dans un fichier temporaire, puis remplacement : en cas d'échec,
  l'ancienne version valide n'est jamais écrasée.
- Fichiers bruts en lecture seule (`440`), jamais modifiés ensuite.
- Télécharge aussi les **métadonnées** de chaque jeu (date de mise à jour par la SNCF),
  pour l'état d'alimentation affiché dans le dashboard.
- Jeux de la carte (réseau ferré, gares, contours des régions) : seulement les
  colonnes utiles (9 Mo au lieu de 45). Un échec ici donne un simple
  avertissement : la carte garde les fichiers de la collecte précédente.

### Étape 2 — Prétraitement (`src/preprocess.py`)

Met les trois jeux (TER, Intercités, TGV) **au même format**, les nettoie, calcule
les indicateurs, puis écrit :

| Fichier (`data/processed/`) | Contenu |
|---|---|
| `regularite_mensuelle.csv` | Table de base : une ligne = un mois × un périmètre (région TER ou liaison Intercités / TGV). Comptages (trains prévus, circulés, annulés, à l'heure, en retard), taux, variables de temps (année, mois, saison), catégorie de fiabilité |
| `tgv_retards.csv` | TGV : durée des retards (plus de 15, 30, 60 min, retard moyen) et causes |
| `etat_alimentation.csv` | Par type de train : premier et dernier mois publiés, date de mise à jour SNCF, date de collecte |

Règles de nettoyage, identiques pour les trois jeux (chaque ligne retirée est comptée dans le log) :
- date illisible, comptages manquants ou négatifs : ligne retirée ;
- mois sans aucun train prévu (ligne fermée, confinement 2020…) : ligne retirée ;
- comptages impossibles (plus de retards que de trains circulés…) : ligne retirée ;
- doublons (même mois, même périmètre) : additionnés ;
- TGV : liaisons internationales retirées (analyse sur la France) ;
- TER : anciennes régions (avant 2016) et lots ouverts à la concurrence rattachés à leur région actuelle.

### Étape 2 bis — Données de la carte (`src/preparer_carte.py`)

Les données de régularité ne donnent que la gare de départ et la gare d'arrivée.
Pour dessiner chaque liaison sur son **tracé réel**, le script :
1. construit le graphe du réseau ferré exploité (tracé et vitesse maximale de chaque
   tronçon, publiés par SNCF Réseau ; lignes fermées ou neutralisées retirées) ;
2. raccorde les tronçons qui ne se touchent pas exactement dans les données
   (jusqu'à 60 m, ou 500 m pour deux lignes qui se rejoignent dans une gare) ;
3. cherche l'itinéraire avec l'algorithme de **Dijkstra** : le plus **rapide**
   pour un TGV (les LGV sont donc préférées), le plus **court** sur les lignes
   classiques pour un Intercités (LGV interdites) ;
4. contrôle chaque tracé (avertissement s'il est plus de 2 fois plus long que la
   ligne droite), puis le simplifie pour l'affichage.

Résultat : 110 liaisons sur 110 suivent les voies, en 1 seconde environ.
Sorties : `carte_liaisons.json` (tronçons empruntés par chaque liaison),
`carte_troncons.json` (géométrie des tronçons), `carte_gares.csv`, `carte_regions.json`.
Deux liaisons qui passent sur les mêmes voies (ex. LGV Paris–Lyon) ont des tronçons
en commun : au clic sur une liaison, le dashboard montre l'état de toutes celles qui
passent par ses voies.
C'est une **reconstitution** : un train réel peut parfois passer ailleurs.

### Étape 3 — Dashboard (`app/`)

| Page | Contenu |
|---|---|
| **Synthèse du mois** | 4 indicateurs clés (trains prévus, régularité, retards, annulations) comparés au mois précédent et à l'année précédente, répartition des trains, liaisons ou régions les moins régulières |
| **Données** | Tableau filtrable et triable sur une période, export Excel |
| **Dynamique** | Tendance dans le temps (lissage sur 12 mois) et saisonnalité |
| **Carte** | Liaisons TGV / Intercités sur leur tracé réel, régions pour le TER. Couleur : fiabilité du mois ou évolution sur un an ; épaisseur : nombre de trains. Survol : chiffres de la liaison. Clic : la liaison et toutes celles qui passent par les mêmes voies restent en couleur (les autres s'estompent), avec leur classement sous la carte. Filtre par gare |
| **Détails TGV** | Causes et durée des retards |
| **Glossaire et méthodologie** | Définitions (retard, annulation selon le service) et calculs |

La barre latérale indique l'état d'alimentation de chaque jeu : à jour, en retard ou interrompu.

---

## Choix d'analyse

- **On ne fait jamais la moyenne de taux.** On additionne d'abord les trains
  (liaisons, régions, mois), puis on recalcule les taux. Sinon, une liaison de 10
  trains pèserait autant qu'une liaison de 1 000.
- **Régularité** (indicateur officiel) = trains à l'heure / trains circulés.
  **Fiabilité** = trains à l'heure / trains *prévus* : elle compte aussi les annulations.
- **Catégorie de fiabilité** (de « Très mauvaise » à « Très bonne ») : la fiabilité
  d'un mois comparée à tout l'historique du **même type de train** (centiles 10, 35,
  65 et 90). TER, Intercités et TGV ne sont pas comparés entre eux, car leurs
  seuils de retard diffèrent (voir le Glossaire).
- **Petits volumes** : une liaison de moins de 50 trains prévus dans le mois n'est
  pas classée (ni dans les classements, ni en couleur sur la carte), car deux ou
  trois retards suffiraient à la faire changer de catégorie.

---

## Configuration (`config/config.env`)

Tous les paramètres sont centralisés : aucun chemin, URL ni seuil n'est écrit en dur dans le code.

| Paramètre | Rôle |
|---|---|
| `API_BASE_URL`, `DATASETS` | API SNCF et jeux de régularité à collecter |
| `CARTE_DATASETS`, `REGIONS_*` | Jeux de la carte : colonnes gardées et filtres |
| `RAW_DIR`, `PROCESSED_DIR`, `LOG_DIR` | Dossiers de travail |
| `CURL_*` | Délais et nombre de tentatives de téléchargement |
| `ALERTE_DECALAGE_MAX_OK`, `ALERTE_DECALAGE_MAX_RETARD` | Seuils (en mois) de l'état d'alimentation |
| `CLASSEMENT_VOLUME_MIN` | Trains prévus minimum pour être classé (50) |
| `CARTE_EVOLUTION_STABLE`, `CARTE_EVOLUTION_FORTE` | Seuils (en points) de la vue « Évolution sur un an » de la carte |

---

## Robustesse et sécurité

- **Logs** : un seul fichier par exécution, `logs/pipeline_AAAAMMJJ_HHMMSS.log`, même
  format pour Bash et Python (`date [NIVEAU] [étape] message`).
- **Arrêt propre** : une erreur à la collecte ou au prétraitement arrête le pipeline
  avec un message clair. L'étape de la carte est facultative : en cas d'échec, le
  dashboard s'ouvre quand même.
- **Écritures sûres** : chaque fichier est écrit dans un fichier temporaire, puis renommé.
- **Droits d'accès** : `umask 027` (fichiers en `640`, dossiers en `750`), données brutes en `440`.
- **Dashboard local** : lancé par `run.sh`, Streamlit écoute seulement sur `localhost`
  (pas d'accès depuis les autres appareils du réseau).

---

## Structure du projet

```
projet_sncf/
├── run.sh                    point d'entrée unique du pipeline
├── config/config.env         configuration
├── scripts/
│   ├── collect.sh            étape 1 : collecte (Bash + curl)
│   └── utils.sh              fonctions partagées (logs, recherche de Python)
├── src/
│   ├── preprocess.py         étape 2 : prétraitement
│   └── preparer_carte.py     étape 2 bis : tracés de la carte
├── app/
│   ├── app.py                dashboard : menu des pages
│   ├── donnees.py            chargement et calculs partagés
│   ├── composants.py         blocs réutilisables (style, filtres, KPI, graphiques)
│   ├── carte.py              carte (pydeck)
│   └── vues/                 une page par fichier
├── data/raw/                 données brutes (non versionnées)
├── data/processed/           données préparées (non versionnées)
├── logs/                     journaux d'exécution (non versionnés)
└── requirements.txt          bibliothèques Python, versions figées
```

---

## Sources et licences

| Données | Producteur | Licence |
|---|---|---|
| Régularité mensuelle TER, Intercités et TGV (par liaison) | SNCF, via [SNCF Open Data](https://data.sncf.com) | ODbL |
| Réseau ferré : tracé, vitesse maximale, statut et LGV des lignes | SNCF Réseau, via SNCF Open Data | ODbL |
| Gares de voyageurs (position) | SNCF, via SNCF Open Data | ODbL |
| Contours des régions | IGN, INSEE et Natural Earth, via [Opendatasoft](https://public.opendatasoft.com/explore/dataset/georef-france-region/) | Licence Ouverte 2.0 |
| Fond de carte | © OpenStreetMap contributors, © CARTO | ODbL / conditions CARTO |

Projet étudiant réalisé à partir des données ouvertes, sans lien officiel avec la SNCF.

---

## Limites connues

- **Intercités** : la SNCF ne publie plus ces données depuis mai 2026 (flux
  « interrompu » dans le dashboard). Choisir un mois jusqu'à mai 2026 pour les voir.
- **TER** : publié par région uniquement. Impossible de descendre à la ligne ou à la gare.
- **Seuils de retard différents** selon le service (5, 10 ou 15 min) : la régularité
  du TER ne se compare pas directement à celle du TGV ou des Intercités.
- **Tracés de la carte** reconstitués sur le réseau réel : très réalistes, mais ce
  ne sont pas les itinéraires officiels des trains.
