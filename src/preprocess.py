#!/usr/bin/env python3
"""
preprocess.py — ÉTAPE 2 du pipeline : prétraitement des données SNCF

Lit les 3 fichiers bruts de data/raw/ (TER, Intercités, TGV), les nettoie,
les met tous au même format, puis écrit dans data/processed/ :

1. regularite_mensuelle.csv
   Une ligne = un mois x un périmètre (région ou liaison) x un type de train.

     date                premier jour du mois (AAAA-MM-01)
     annee               année (AAAA)
     mois                numéro du mois (de 1 à 12)
     nom_mois            nom du mois (Janvier à Décembre)
     saison              Hiver, Printemps, Été ou Automne
     type_train          "TER", "Intercités" ou "TGV"
     perimetre           TER : région actuelle ; Intercités/TGV : "DÉPART → ARRIVÉE"
     region              TER : région actuelle (découpage 2016 : anciennes régions et lots
                         ouverts à la concurrence additionnés) ; vide sinon
     gare_depart         Intercités/TGV ; vide pour le TER
     gare_arrivee        Intercités/TGV ; vide pour le TER
     service_tgv         TGV : "National"; vide sinon
                         (liaisons en France uniquement : liaisons internationales retirées)
     trains_prevus       trains programmés
     trains_circules     trains ayant réellement circulé
     trains_annules      trains annulés
     trains_a_l_heure    trains arrivés à l'heure (calcul = circulés - en retard)
     trains_en_retard    trains arrivés en retard
     taux_regularite     % de trains à l'heure parmi ceux qui ont circulé
     taux_annulation     % de trains annulés parmi les trains prévus
     taux_sans_probleme  % de trains à l'heure parmi les trains PRÉVUS (compte à la fois retards et annulations)
     categorie_fiabilite Très mauvaise / Mauvaise / Moyenne / Bonne / Très bonne, selon taux_sans_probleme
                         comparé aux autres mois du MÊME type de train (centiles 10, 35, 65, 90) :
                         10 % des mois les pires / 25 % / 30 % / 25 % / 10 % des mois les meilleurs

2. tgv_retards.csv
   TGV, par liaison et par mois : nombre de trains en retard, retards de plus de
   15 / 30 / 60 min, retard moyen des trains en retard (min), et répartition (en %)
   des causes des retards de plus de 15 min (à pondérer par retards_sup_15).

3. etat_alimentation.csv
   Une ligne par type de train : premier et dernier mois disponibles,
   date de la dernière collecte, date de dernière mise à jour du jeu par la SNCF
   (lue dans data/raw/metadata/). Sert aux alertes « données à jour » du dashboard.

Les fichiers bruts sont seulement LUS, jamais modifiés.

Usage : python src/preprocess.py   (normalement appelé par run.sh)
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

# =============================================================================
# CONFIGURATION
# =============================================================================

# --- Localisation du projet (aucun chemin en dur) ----------------------------
# Les dossiers viennent de config/config.env, transmis par run.sh via des
# variables d'environnement. Valeurs par défaut si le script est lancé seul.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR_REL = os.environ.get("RAW_DIR", "data/raw")
PROCESSED_DIR_REL = os.environ.get("PROCESSED_DIR", "data/processed")
LOG_DIR_REL = os.environ.get("LOG_DIR", "logs")
RAW_DIR = PROJECT_ROOT / RAW_DIR_REL
PROCESSED_DIR = PROJECT_ROOT / PROCESSED_DIR_REL
METADATA_DIR_REL = os.environ.get("METADATA_DIR", "data/raw/metadata")
METADATA_DIR = PROJECT_ROOT / METADATA_DIR_REL

# Lancé par run.sh : on écrit dans le fichier de log commun (LOG_FILE).
# Lancé seul : on crée notre propre fichier, comme collect.sh.
LOG_FILE = Path(
    os.environ.get("LOG_FILE")
    or PROJECT_ROOT / LOG_DIR_REL / f"preprocess_{datetime.now():%Y%m%d_%H%M%S}.log"
)
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
LOG_TAG = "preprocess"

# --- Fichiers bruts à traiter (un par type de train) -------------------------
# Les noms correspondent aux identifiants listés dans DATASETS (config.env).
FICHIERS_BRUTS = {
    "TER": "regularite-mensuelle-ter.json",
    "Intercités": "regularite-mensuelle-intercites.json",
    "TGV": "regularite-mensuelle-tgv-aqst.json",
}

# --- Format commun de sortie -------------------------------------------------
CLES = ["date", "type_train", "perimetre", "region", "gare_depart", "gare_arrivee", "service_tgv"]
COMPTAGES = ["trains_prevus", "trains_circules", "trains_annules", "trains_en_retard"]
INDICATEURS = ["taux_regularite", "taux_annulation", "taux_sans_probleme"]

# Ordre des colonnes dans le CSV final
COLONNES_SORTIE = [
    "date", "annee", "mois", "nom_mois", "saison",
    "type_train", "perimetre", "region", "gare_depart", "gare_arrivee", "service_tgv",
    "trains_prevus", "trains_circules", "trains_annules", "trains_a_l_heure", "trains_en_retard",
    "taux_regularite", "taux_annulation", "taux_sans_probleme", "categorie_fiabilite",
]

# --- Régions TER : ancien découpage (avant 2016) → région actuelle -----------
# Les données TER utilisent les anciennes régions jusqu'en 2017-2020 selon les
# cas, puis les nouvelles. Cette table permet de suivre une région dans le temps.
REGIONS_2016 = {
    # Régions inchangées ou déjà au nouveau découpage (orthographe officielle)
    "Bretagne": "Bretagne",
    "Pays-de-la-Loire": "Pays de la Loire",
    "Provence Alpes Côte d'Azur": "Provence-Alpes-Côte d'Azur",
    "Auvergne-Rhône-Alpes": "Auvergne-Rhône-Alpes",
    "Bourgogne-Franche-Comté": "Bourgogne-Franche-Comté",
    "Centre Val-de-Loire": "Centre-Val de Loire",
    "Grand Est": "Grand Est",
    "Hauts-de-France": "Hauts-de-France",
    "Normandie": "Normandie",
    "Nouvelle Aquitaine": "Nouvelle-Aquitaine",
    "Occitanie": "Occitanie",
    # Anciennes régions
    "Alsace": "Grand Est",
    "Champagne Ardenne": "Grand Est",
    "Lorraine": "Grand Est",
    "Aquitaine": "Nouvelle-Aquitaine",
    "Limousin": "Nouvelle-Aquitaine",
    "Poitou Charentes": "Nouvelle-Aquitaine",
    "Auvergne": "Auvergne-Rhône-Alpes",
    "Rhône Alpes": "Auvergne-Rhône-Alpes",
    "Basse Normandie": "Normandie",
    "Haute Normandie": "Normandie",
    "Bourgogne": "Bourgogne-Franche-Comté",
    "Franche Comté": "Bourgogne-Franche-Comté",
    "Centre": "Centre-Val de Loire",
    "Languedoc Roussillon": "Occitanie",
    "Midi Pyrénées": "Occitanie",
    "Nord Pas de Calais": "Hauts-de-France",
    "Picardie": "Hauts-de-France",
    # Lots TER ouverts à la concurrence, exploités depuis décembre 2024 par des
    # filiales SNCF et publiés à part : ce ne sont pas de nouvelles régions,
    # leurs trains ont été retirés du total de la région, on les y rattache donc.
    "Etoile Amiens": "Hauts-de-France",
    "Loire Océan": "Pays de la Loire",
    "Sud Azur": "Provence-Alpes-Côte d'Azur",
}

# --- Périmètre d'analyse : liaisons en France uniquement ---------------------
# Gares hors de France, relevées dans les liaisons TGV internationales.
# Certaines liaisons vers l'étranger sont classées « National » dans les
# données SNCF (ex. Paris – Barcelone, 12 mois) : on exclut donc par gare,
# et pas seulement selon le service (National / International).
GARES_ETRANGERES = {
    "BARCELONA", "FRANCFORT", "GENEVE", "ITALIE", "LAUSANNE", "MADRID", "STUTTGART", "ZURICH",
}

# --- Causes de retard TGV : nom brut → nom lisible ---------------------------
CAUSES_TGV = {
    "prct_cause_externe": "cause_externe",
    "prct_cause_infra": "cause_infrastructure",
    "prct_cause_gestion_trafic": "cause_gestion_trafic",
    "prct_cause_materiel_roulant": "cause_materiel_roulant",
    "prct_cause_gestion_gare": "cause_gestion_gare",
    "prct_cause_prise_en_charge_voyageurs": "cause_prise_en_charge_voyageurs",
}

# --- Durée des retards TGV : nom brut → nom lisible ---------------------------
COLONNES_RETARDS_TGV = {
    "nb_train_retard_arrivee": "trains_en_retard",
    "nb_train_retard_sup_15": "retards_sup_15",
    "nb_train_retard_sup_30": "retards_sup_30",
    "nb_train_retard_sup_60": "retards_sup_60",
    "retard_moyen_arrivee": "retard_moyen_min",
}

# --- Mois : numéro → nom, et numéro → saison ---------------------------------
NOMS_MOIS = {
    1: "Janvier", 2: "Février", 3: "Mars", 4: "Avril", 5: "Mai", 6: "Juin",
    7: "Juillet", 8: "Août", 9: "Septembre", 10: "Octobre", 11: "Novembre", 12: "Décembre",
}
# Découpage météorologique : 3 mois entiers par saison
SAISONS = {
    12: "Hiver", 1: "Hiver", 2: "Hiver",
    3: "Printemps", 4: "Printemps", 5: "Printemps",
    6: "Été", 7: "Été", 8: "Été",
    9: "Automne", 10: "Automne", 11: "Automne",
}

# --- Catégories de fiabilité (basées sur taux_sans_probleme) -----------------
# Seuils = centiles calculés SÉPARÉMENT pour chaque type de train,
# car TER, Intercités et TGV ne sont pas comparables entre eux.
CENTILES_FIABILITE = [0.10, 0.35, 0.65, 0.90]
CATEGORIES_FIABILITE = ["Très mauvaise", "Mauvaise", "Moyenne", "Bonne", "Très bonne"]

# =============================================================================
# LOGS (même format que scripts/utils.sh)
# =============================================================================

def _log(niveau: str, message: str) -> None:
    """Écrit une ligne horodatée dans le terminal ET dans le fichier de log."""
    ligne = f"{datetime.now():%Y-%m-%d %H:%M:%S} [{niveau}] [{LOG_TAG}] {message}"
    print(ligne, file=sys.stderr)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(ligne + "\n")


def log_info(message: str) -> None:
    _log("INFO ", message)


def log_warn(message: str) -> None:
    _log("WARN ", message)


def log_error(message: str) -> None:
    _log("ERROR", message)


def log_step(message: str) -> None:
    _log("STEP ", f"========== {message} ==========")


# pandas est importé APRÈS les fonctions de log : s'il manque, on peut
# afficher un message clair au lieu d'une erreur Python illisible.
try:
    import pandas as pd
except ImportError:
    log_error("pandas est introuvable. Activez le venv puis : pip install -r requirements.txt")
    sys.exit(1)


class ErreurPretraitement(Exception):
    """Erreur attendue (fichier absent, contrôle en échec...) : arrêt propre."""


# =============================================================================
# 1. CHARGEMENT
# =============================================================================

def charger(type_train: str) -> pd.DataFrame:
    """Lit le fichier JSON brut d'un type de train et le renvoie en DataFrame."""
    chemin = RAW_DIR / FICHIERS_BRUTS[type_train]
    if not chemin.is_file():
        raise ErreurPretraitement(
            f"{RAW_DIR_REL}/{chemin.name} introuvable : lancez d'abord la collecte (bash run.sh)."
        )
    with open(chemin, encoding="utf-8") as f:
        brut = pd.DataFrame(json.load(f))
    log_info(f"{type_train} : {len(brut)} lignes lues dans {RAW_DIR_REL}/{chemin.name}")
    return brut


# =============================================================================
# 2. MISE AU FORMAT COMMUN (une fonction par jeu de données)
# =============================================================================

def format_ter(brut: pd.DataFrame) -> pd.DataFrame:
    """TER : une ligne par RÉGION ACTUELLE (découpage 2016) et par mois.

    Les anciennes régions (avant 2016) et les lots ouverts à la concurrence
    (Etoile Amiens…) sont additionnés dans leur région actuelle, comme si le
    découpage 2016 avait toujours existé.
    Si un des périmètres d'une région n'a pas de comptage un mois donné
    (ex. Lorraine 2013), toute la région est mise à vide ce mois-là, puis
    retirée au nettoyage : un total incomplet serait trompeur.
    """
    df = pd.DataFrame({
        "date": brut["date"],
        "perimetre": brut["region"],
        "region": brut["region"].map(REGIONS_2016),
        **{
            "trains_prevus": brut["nombre_de_trains_programmes"],
            "trains_circules": brut["nombre_de_trains_ayant_circule"],
            "trains_annules": brut["nombre_de_trains_annules"],
            "trains_en_retard": brut["nombre_de_trains_en_retard_a_l_arrivee"],
        },
    })
    # Signale les noms de région absents de la table REGIONS_2016
    sans_region = sorted(df.loc[df["region"].isna(), "perimetre"].dropna().unique())
    if sans_region:
        log_warn(f"TER : périmètres sans région attribuée : {', '.join(sans_region)}")

    # Regroupement par région actuelle (un périmètre inconnu garde son propre nom)
    df = df.assign(perimetre=df["region"].fillna(df["perimetre"]))

    def sommer(serie: pd.Series) -> float:
        """Somme, ou vide si une seule valeur manque (total incomplet = inutilisable)."""
        return serie.sum(min_count=len(serie))

    regroupe = df.groupby(["date", "perimetre"], as_index=False).agg(
        region=("region", "first"),
        **{colonne: (colonne, sommer) for colonne in COMPTAGES},
    )
    log_info(f"TER : {len(df)} lignes publiées regroupées en {len(regroupe)} lignes région × mois (découpage 2016)")
    return regroupe.assign(type_train="TER", gare_depart=None, gare_arrivee=None, service_tgv=None)


def format_intercites(brut: pd.DataFrame) -> pd.DataFrame:
    """Intercités : une ligne par liaison (gare de départ → gare d'arrivée) et par mois."""
    return pd.DataFrame({
        "date": brut["date"],
        "type_train": "Intercités",
        "perimetre": brut["depart"] + " → " + brut["arrivee"],
        "region": None,
        "gare_depart": brut["depart"],
        "gare_arrivee": brut["arrivee"],
        "service_tgv": None,
        "trains_prevus": brut["nombre_de_trains_programmes"],
        "trains_circules": brut["nombre_de_trains_ayant_circule"],
        "trains_annules": brut["nombre_de_trains_annules"],
        "trains_en_retard": brut["nombre_de_trains_en_retard_a_l_arrivee"],
    })


def format_tgv(brut: pd.DataFrame) -> pd.DataFrame:
    """TGV : une ligne par liaison, par service (National/International) et par mois.

    Le jeu TGV ne donne pas le nombre de trains ayant circulé : on le calcule
    (trains prévus - trains annulés).
    """
    return pd.DataFrame({
        "date": brut["date"],
        "type_train": "TGV",
        "perimetre": brut["gare_depart"] + " → " + brut["gare_arrivee"],
        "region": None,
        "gare_depart": brut["gare_depart"],
        "gare_arrivee": brut["gare_arrivee"],
        "service_tgv": brut["service"],
        "trains_prevus": brut["nb_train_prevu"],
        "trains_circules": brut["nb_train_prevu"] - brut["nb_annulation"],
        "trains_annules": brut["nb_annulation"],
        "trains_en_retard": brut["nb_train_retard_arrivee"],
    })


# =============================================================================
# 3. NETTOYAGE
# =============================================================================

def retirer(df: pd.DataFrame, a_retirer: pd.Series, raison: str, type_train: str) -> pd.DataFrame:
    """Retire les lignes où a_retirer vaut True, en le signalant dans les logs."""
    nb = int(a_retirer.sum())
    if nb > 0:
        log_warn(f"{type_train} : {nb} ligne(s) retirée(s) : {raison}")
    return df[~a_retirer]


def nettoyer(df: pd.DataFrame, type_train: str) -> pd.DataFrame:
    """Applique les mêmes règles de nettoyage aux 3 jeux, une fois au format commun."""
    # Dates "AAAA-MM" → vraie date (1er du mois). Une date illisible devient vide.
    df = df.assign(date=pd.to_datetime(df["date"], format="%Y-%m", errors="coerce"))
    df = retirer(df, df["date"].isna(), "date illisible", type_train)

    # Comptages manquants (ex. TER Lorraine 2013-2015)
    df = retirer(df, df[COMPTAGES].isna().any(axis=1), "comptages manquants", type_train)

    # Mois sans aucun train prévu (ligne fermée, confinement 2020...) : rien à mesurer
    df = retirer(df, df["trains_prevus"] == 0, "aucun train prévu ce mois-là", type_train)

    # Comptages négatifs
    df = retirer(df, (df[COMPTAGES] < 0).any(axis=1), "comptage négatif", type_train)

    # Comptages impossibles
    incoherent = (
        (df["trains_circules"] > df["trains_prevus"])
        | (df["trains_annules"] > df["trains_prevus"])
        | (df["trains_en_retard"] > df["trains_circules"])
    )
    df = retirer(df, incoherent, "comptages incohérents (ex. plus de retards que de trains)", type_train)

    # Doublons : plusieurs lignes pour le même mois et le même périmètre
    # (ex. Intercités Paris → Toulouse : 2 lignes par mois depuis 2022).
    # On les additionne pour obtenir le total de la liaison.
    avant = len(df)
    df = df.groupby(CLES, dropna=False, as_index=False)[COMPTAGES].sum()
    if len(df) < avant:
        log_info(f"{type_train} : {avant - len(df)} ligne(s) en double additionnée(s)")

    df[COMPTAGES] = df[COMPTAGES].astype("int64")
    return df

def garder_france(df: pd.DataFrame, type_train: str) -> pd.DataFrame:
    """Périmètre d'analyse : liaisons Intercités et TGV en France uniquement.

    TGV : service « National » ET aucune gare étrangère. Intercités : aucune gare
    étrangère (filet de sécurité : ils sont aujourd'hui tous en France).
    """
    if type_train == "TER":
        return df
    a_retirer = df["gare_depart"].isin(GARES_ETRANGERES) | df["gare_arrivee"].isin(GARES_ETRANGERES)
    if type_train == "TGV":
        a_retirer |= df["service_tgv"] != "National"
    return retirer(df, a_retirer, "liaisons internationales (hors périmètre France)", type_train)


# =============================================================================
# 4. INDICATEURS
# =============================================================================

def calculer_indicateurs(df: pd.DataFrame) -> pd.DataFrame:
    """Calcule le nombre de trains à l'heure et les taux, de la même façon pour les 3 types de train.

    taux_regularite : vide si aucun train n'a circulé (division par zéro).
    """
    circules = df["trains_circules"]
    a_l_heure = circules - df["trains_en_retard"]
    return df.assign(
        trains_a_l_heure=a_l_heure,
        taux_regularite=(a_l_heure / circules * 100).where(circules > 0).round(2),
        taux_annulation=(df["trains_annules"] / df["trains_prevus"] * 100).round(2),
        taux_sans_probleme=(a_l_heure / df["trains_prevus"] * 100).round(2),
    )


def ajouter_variables_temps(df: pd.DataFrame) -> pd.DataFrame:
    """Ajoute l'année, le numéro du mois, le nom du mois et la saison à partir de la date."""
    numero_mois = df["date"].dt.month
    return df.assign(
        annee=df["date"].dt.year,
        mois=numero_mois,
        nom_mois=numero_mois.map(NOMS_MOIS),
        saison=numero_mois.map(SAISONS),
    )


def ajouter_categorie_fiabilite(df: pd.DataFrame) -> pd.DataFrame:
    """Classe chaque mois de Très mauvaise à Très bonne selon taux_sans_probleme.

    Les seuils sont calculés séparément pour chaque type de train
    (centiles de CENTILES_FIABILITE), puis écrits dans les logs.
    """
    categories = pd.Series(index=df.index, dtype="object")
    for type_train, groupe in df.groupby("type_train"):
        seuils = groupe["taux_sans_probleme"].quantile(CENTILES_FIABILITE).round(2).tolist()
        bornes = [float("-inf"), *seuils, float("inf")]
        categories[groupe.index] = pd.cut(
            groupe["taux_sans_probleme"], bins=bornes, labels=CATEGORIES_FIABILITE, right=False
        ).astype("object")
        log_info(f"{type_train} : seuils de fiabilité = {' / '.join(f'{s} %' for s in seuils)}")
    return df.assign(categorie_fiabilite=categories)


def preparer_retards_tgv(brut: pd.DataFrame) -> pd.DataFrame:
    """Table des retards TGV par liaison et par mois : durée des retards et causes.

    - retards_sup_15 / _30 / _60 : trains arrivés avec plus de 15 / 30 / 60 min de retard
    - retard_moyen_min : retard moyen à l'arrivée des trains en retard (minutes)
    - cause_* : répartition (en %) des causes des retards de PLUS DE 15 MIN
      (vérifié dans les données : une liaison-mois sans retard > 15 min n'a, dans
      la très grande majorité des cas, aucune cause renseignée). Vides si non
      renseignées. Pour les additionner, pondérer par retards_sup_15.
    Durées incohérentes (ex. plus de retards > 60 min que > 30 min, erreur de la
    source sur quelques centaines de lignes) : seules les colonnes de durée sont
    mises à vide ; la ligne reste utilisée pour le nombre de retards et le retard moyen.
    """
    df = pd.DataFrame({
        "date": pd.to_datetime(brut["date"], format="%Y-%m", errors="coerce"),
        "service_tgv": brut["service"],
        "gare_depart": brut["gare_depart"],
        "gare_arrivee": brut["gare_arrivee"],
        **{nouveau: brut[ancien] for ancien, nouveau in COLONNES_RETARDS_TGV.items()},
        **{nouveau: brut[ancien] for ancien, nouveau in CAUSES_TGV.items()},
    })
    international = (
        (df["service_tgv"] != "National")
        | df["gare_depart"].isin(GARES_ETRANGERES) | df["gare_arrivee"].isin(GARES_ETRANGERES)
    )
    df = retirer(df, international, "liaisons internationales (hors périmètre France)", "TGV retards")
    df = retirer(df, df["date"].isna() | (df["trains_en_retard"].fillna(0) <= 0),
                 "date illisible ou aucun train en retard", "TGV retards")

    # Durées incohérentes : on vide le détail des durées, on garde la ligne
    durees = ["retards_sup_15", "retards_sup_30", "retards_sup_60"]
    incoherent = (
        (df["retards_sup_60"] > df["retards_sup_30"])
        | (df["retards_sup_30"] > df["retards_sup_15"])
        | (df["retards_sup_15"] > df["trains_en_retard"])
    )
    df.loc[incoherent, durees] = float("nan")
    if incoherent.any():
        log_warn(f"TGV retards : durées incohérentes sur {int(incoherent.sum())} ligne(s) "
                 "(ex. plus de retards > 60 min que > 30 min) : détail des durées mis à vide")

    # Causes toutes à 0 = non renseignées : vides (la ligne reste utile pour le reste)
    causes = list(CAUSES_TGV.values())
    sans_cause = df[causes].fillna(0).sum(axis=1) == 0
    df.loc[sans_cause, causes] = float("nan")
    if sans_cause.any():
        log_info(f"TGV retards : causes non renseignées sur {int(sans_cause.sum())} ligne(s), "
                 "gardées pour la durée des retards")
    return df.drop(columns="service_tgv").sort_values(["gare_depart", "gare_arrivee", "date"])


def lire_date_maj_sncf(fichier_brut: str) -> pd.Timestamp | None:
    """Date de dernière modification du jeu par la SNCF (métadonnées de l'étape 1).

    Renvoie None si les métadonnées sont absentes ou illisibles :
    le dashboard affichera alors « inconnue », sans bloquer le pipeline.
    """
    chemin = METADATA_DIR / fichier_brut
    try:
        with open(chemin, encoding="utf-8") as f:
            return pd.Timestamp(json.load(f)["metas"]["default"]["modified"])
    except (OSError, ValueError, KeyError, TypeError):
        log_warn(f"Métadonnées absentes ou illisibles : {METADATA_DIR_REL}/{fichier_brut}")
        return None


def preparer_etat_alimentation(regularite: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par type de train : période couverte, date de collecte, date de mise à jour SNCF.

    Le décalage et le statut (à jour / en retard / interrompu) dépendent de la
    date du jour : ils sont calculés par le dashboard, au moment de l'affichage.
    """
    lignes = []
    for type_train, fichier in FICHIERS_BRUTS.items():
        dates = regularite.loc[regularite["type_train"] == type_train, "date"]
        date_maj = lire_date_maj_sncf(fichier)
        collecte = datetime.fromtimestamp((RAW_DIR / fichier).stat().st_mtime)
        lignes.append({
            "type_train": type_train,
            "dataset_id": Path(fichier).stem,
            "premier_mois": dates.min(),
            "dernier_mois": dates.max(),
            "date_collecte": f"{collecte:%Y-%m-%d %H:%M}",
            "date_maj_sncf": f"{date_maj:%Y-%m-%d}" if date_maj is not None else None,
        })
        date_txt = lignes[-1]["date_maj_sncf"]
        log_info(
            f"{type_train} : données jusqu'à {dates.max():%Y-%m}, mises à jour par la SNCF "
            + (f"le {date_txt}" if date_txt else "à une date inconnue")
        )
    return pd.DataFrame(lignes)

# =============================================================================
# 5. CONTRÔLES FINAUX ET SAUVEGARDE
# =============================================================================

def verifier(df: pd.DataFrame) -> None:
    """Contrôles du résultat avant écriture. Lève une erreur si un contrôle échoue."""
    erreurs = []
    if df.empty:
        erreurs.append("aucune ligne en sortie")
    if df.duplicated(CLES).any():
        erreurs.append(f"{int(df.duplicated(CLES).sum())} doublon(s) restant(s)")
    for colonne in INDICATEURS:
        hors_bornes = ~df[colonne].dropna().between(0, 100)
        if hors_bornes.any():
            erreurs.append(f"{colonne} hors de [0, 100] sur {int(hors_bornes.sum())} ligne(s)")
    types_absents = set(FICHIERS_BRUTS) - set(df["type_train"])
    if types_absents:
        erreurs.append(f"type(s) de train absent(s) : {', '.join(sorted(types_absents))}")
    gares = set(df["gare_depart"].dropna()) | set(df["gare_arrivee"].dropna())
    if gares & GARES_ETRANGERES:
        erreurs.append(f"gare(s) étrangère(s) restante(s) : {', '.join(sorted(gares & GARES_ETRANGERES))}")
    if erreurs:
        raise ErreurPretraitement("contrôles finaux en échec : " + " ; ".join(erreurs))
    log_info("Contrôles finaux OK (pas de doublon, taux entre 0 et 100, 3 types de train, aucune gare étrangère)")


def sauvegarder(df: pd.DataFrame, nom_fichier: str) -> None:
    """Écrit un CSV dans data/processed/.

    On écrit d'abord un fichier temporaire, puis on le renomme : en cas
    d'échec, l'ancienne version valide n'est jamais écrasée (comme collect.sh).
    """
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    final = PROCESSED_DIR / nom_fichier
    temporaire = PROCESSED_DIR / f".{nom_fichier}.tmp"
    try:
        df.to_csv(temporaire, index=False, date_format="%Y-%m-%d", encoding="utf-8")
        temporaire.replace(final)
    finally:
        temporaire.unlink(missing_ok=True)   # ne fait rien si le renommage a réussi
    log_info(f"  OK : {len(df)} lignes → {PROCESSED_DIR_REL}/{nom_fichier}")


# =============================================================================
# PROGRAMME PRINCIPAL
# =============================================================================

def main() -> None:
    log_step("ÉTAPE 2 : PRÉTRAITEMENT")

    bruts = {type_train: charger(type_train) for type_train in FICHIERS_BRUTS}

    mise_au_format = {"TER": format_ter, "Intercités": format_intercites, "TGV": format_tgv}
    morceaux = []
    for type_train, fonction in mise_au_format.items():
        # Format commun → nettoyage → périmètre France (liaisons internationales retirées)
        propre = garder_france(nettoyer(fonction(bruts[type_train]), type_train), type_train)
        log_info(
            f"{type_train} : {len(propre)} lignes propres, "
            f"de {propre['date'].min():%Y-%m} à {propre['date'].max():%Y-%m}"
        )
        morceaux.append(propre)

    regularite = calculer_indicateurs(pd.concat(morceaux, ignore_index=True))
    regularite = ajouter_variables_temps(regularite)
    regularite = ajouter_categorie_fiabilite(regularite)
    regularite = regularite.sort_values(["type_train", "perimetre", "service_tgv", "date"])
    verifier(regularite)

    sauvegarder(regularite[COLONNES_SORTIE], "regularite_mensuelle.csv")
    sauvegarder(preparer_retards_tgv(bruts["TGV"]), "tgv_retards.csv")
    sauvegarder(preparer_etat_alimentation(regularite), "etat_alimentation.csv")

    log_step("PRÉTRAITEMENT TERMINÉ AVEC SUCCÈS")


if __name__ == "__main__":
    try:
        main()
    except ErreurPretraitement as erreur:
        log_error(f"Prétraitement interrompu : {erreur}")
        sys.exit(1)
    except Exception as erreur:
        # Erreur imprévue (bug) : on la note dans le log puis on affiche le détail Python
        log_error(f"Erreur inattendue : {type(erreur).__name__} : {erreur}")
        raise
