"""
donnees.py — Chargement des données et calculs partagés par toutes les pages.

Règle d'or : on ne fait JAMAIS la moyenne de taux. On additionne les
comptages (trains prévus, circulés, annulés, en retard), puis on recalcule
les taux. Sinon, une liaison de 10 trains pèserait autant qu'une de 1 000.
"""

import os
from pathlib import Path

import pandas as pd
import streamlit as st


# --- Configuration (aucun chemin ni seuil en dur : tout vient de config/config.env) ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = PROJECT_ROOT / "config" / "config.env"


def lire_config() -> dict[str, str]:
    """Lit les paramètres simples (CLE=valeur) de config/config.env.

    Le dashboard peut être lancé seul (streamlit run app/app.py) : il lit donc
    la configuration lui-même au lieu de dépendre de run.sh. Les tableaux Bash
    (ex. DATASETS=(...)) et les commentaires sont ignorés. Une variable
    d'environnement du même nom est prioritaire (ex. définie par Docker).
    """
    config = {}
    if CONFIG_FILE.is_file():
        for ligne in CONFIG_FILE.read_text(encoding="utf-8").splitlines():
            ligne = ligne.split("#", 1)[0].strip()
            if "=" not in ligne or ligne.endswith("("):
                continue
            cle, valeur = ligne.split("=", 1)
            config[cle.strip()] = valeur.strip().strip('"')
    return {**config, **{cle: os.environ[cle] for cle in config if cle in os.environ}}


CONFIG = lire_config()
PROCESSED_DIR = PROJECT_ROOT / CONFIG.get("PROCESSED_DIR", "data/processed")
FICHIER_REGULARITE = PROCESSED_DIR / "regularite_mensuelle.csv"
FICHIER_ETAT = PROCESSED_DIR / "etat_alimentation.csv"

COMPTAGES = ["trains_prevus", "trains_circules", "trains_annules", "trains_en_retard"]

# Dimension utilisée pour le filtre de chaque page :
# le TER est publié par région, les Intercités et TGV par liaison (donc par gare).
DIMENSION = {"TER": "region", "Intercités": "gare", "TGV": "gare"}
LIBELLE_DIMENSION = {"region": "Régions", "gare": "Gares"}


# =============================================================================
# CHARGEMENT
# =============================================================================

@st.cache_data(show_spinner=False)
def _lire_csv(chemin: str, date_modification: float, colonnes_dates: tuple[str, ...] = ("date",)) -> pd.DataFrame:
    """Lit un CSV une seule fois (mis en cache).

    date_modification fait partie de la clé du cache : si le pipeline
    régénère le fichier, il est relu automatiquement.
    """
    return pd.read_csv(chemin, parse_dates=list(colonnes_dates))


def charger_regularite() -> pd.DataFrame:
    """Renvoie la table de base produite par l'étape 2."""
    if not FICHIER_REGULARITE.is_file():
        st.error(
            "Données introuvables. Lancez d'abord le pipeline depuis le terminal : `bash run.sh`"
        )
        st.stop()
    return _lire_csv(str(FICHIER_REGULARITE), FICHIER_REGULARITE.stat().st_mtime)


def donnees_type(df: pd.DataFrame, type_train: str) -> pd.DataFrame:
    """Lignes d'un type de train.

    TER : les lots ouverts à la concurrence depuis décembre 2024 (Etoile Amiens,
    Loire Océan, Sud Azur) sont publiés à part, mais l'étape 2 les rattache à
    leur région : leurs trains ont été retirés du total régional, donc les
    additionner ne compte rien en double.
    Le filtre ci-dessous est un filet de sécurité : un périmètre inconnu de
    REGIONS_2016 (signalé dans les logs de l'étape 2) est écarté plutôt
    qu'affiché comme une région vide.

    TGV : liaisons nationales uniquement (choix d'analyse : les liaisons
    internationales ont des gares hors de France et un fonctionnement à part).
    """
    lignes = df[df["type_train"] == type_train]
    if type_train == "TER":
        lignes = lignes[lignes["region"].notna()]
    if type_train == "TGV":
        lignes = lignes[lignes["service_tgv"] == "National"]
    return lignes


def par_dimension(df_type: pd.DataFrame, type_train: str) -> pd.DataFrame:
    """Ajoute une colonne 'entite' selon la dimension de la page.

    Pour une gare, on additionne toutes les liaisons qui en partent OU qui y
    arrivent : chaque liaison apparaît donc une fois pour chacune de ses deux
    gares. À utiliser pour comparer des gares, pas pour calculer un total.
    """
    if DIMENSION[type_train] == "region":
        return df_type.assign(entite=df_type["region"])
    return pd.concat(
        [
            df_type.assign(entite=df_type["gare_depart"]),
            df_type.assign(entite=df_type["gare_arrivee"]),
        ],
        ignore_index=True,
    )


# =============================================================================
# CALCULS
# =============================================================================

def ajouter_taux(df: pd.DataFrame) -> pd.DataFrame:
    """Recalcule les taux à partir des comptages (mêmes formules que l'étape 2).

    taux_retard : part des trains PRÉVUS arrivés en retard (comme la tuile « En retard »).
    """
    circules = df["trains_circules"]
    return df.assign(
        taux_regularite=((circules - df["trains_en_retard"]) / circules * 100).where(circules > 0),
        taux_annulation=df["trains_annules"] / df["trains_prevus"] * 100,
        taux_retard=df["trains_en_retard"] / df["trains_prevus"] * 100,
    )


def agreger(df: pd.DataFrame, par: list[str]) -> pd.DataFrame:
    """Additionne les comptages par groupe, puis recalcule les taux."""
    return ajouter_taux(df.groupby(par, as_index=False)[COMPTAGES].sum())


def total(df: pd.DataFrame) -> pd.Series | None:
    """Comptages et taux sur tout le DataFrame (une seule ligne). None si vide."""
    if df.empty:
        return None
    return ajouter_taux(df[COMPTAGES].sum().to_frame().T).iloc[0]


def lisser_12_mois(serie: pd.DataFrame) -> pd.DataFrame:
    """Cumul glissant sur 12 mois des comptages, puis taux recalculés.

    Gomme les variations saisonnières (été, hiver) pour voir la tendance.
    Les 11 premiers mois n'ont pas assez d'historique : ils restent vides.
    """
    serie = serie.sort_values("date").set_index("date")
    cumul = serie[COMPTAGES].rolling(12, min_periods=12).sum()
    return ajouter_taux(cumul).reset_index()


def disponibilite(df: pd.DataFrame) -> pd.DataFrame:
    """Premier et dernier mois disponibles par type de train, et retard en mois
    par rapport au type le plus à jour (ex. Intercités, publié en retard)."""
    dispo = df.groupby("type_train")["date"].agg(debut="min", fin="max")
    plus_recent = dispo["fin"].max()
    dispo["mois_de_retard"] = (
        (plus_recent.year - dispo["fin"].dt.year) * 12 + (plus_recent.month - dispo["fin"].dt.month)
    )
    return dispo


STATUTS_ALIMENTATION = ["À jour", "En retard", "Interrompu"]


def etat_alimentation(aujourd_hui: pd.Timestamp | None = None) -> pd.DataFrame | None:
    """État de chaque service : dernier mois publié, décalage et statut.

    Calculé à l'affichage, et non à l'étape 2, car le statut dépend de la date
    du jour. Seuils : ALERTE_DECALAGE_MAX_OK / _MAX_RETARD dans config.env.
    Renvoie None si etat_alimentation.csv n'existe pas encore.
    """
    if not FICHIER_ETAT.is_file():
        return None
    etat = _lire_csv(
        str(FICHIER_ETAT), FICHIER_ETAT.stat().st_mtime,
        ("premier_mois", "dernier_mois", "date_maj_sncf"),
    ).copy()

    aujourd_hui = aujourd_hui or pd.Timestamp.today()
    dernier = etat["dernier_mois"]
    etat["decalage_mois"] = (aujourd_hui.year - dernier.dt.year) * 12 + (aujourd_hui.month - dernier.dt.month)

    # Valeurs de secours si config.env est incomplet
    max_ok = int(CONFIG.get("ALERTE_DECALAGE_MAX_OK", 2))
    max_retard = int(CONFIG.get("ALERTE_DECALAGE_MAX_RETARD", 4))
    etat["statut"] = pd.cut(
        etat["decalage_mois"],
        bins=[float("-inf"), max_ok, max_retard, float("inf")],
        labels=STATUTS_ALIMENTATION,
    ).astype(str)
    return etat.set_index("type_train")

def mois_par_defaut(df: pd.DataFrame) -> pd.Timestamp:
    """Mois proposé par défaut : le dernier mois disponible pour TOUS les services à jour.

    Exemple : TER jusqu'en oct. 2026, TGV jusqu'en sept. 2026 → sept. 2026.
    Les services en retard ou interrompus sont ignorés pour ne pas bloquer le rapport.
    Sans état d'alimentation, on prend le mois le plus récent des données.
    """
    etat = etat_alimentation()
    if etat is not None:
        a_jour = etat.loc[etat["statut"] == "À jour", "dernier_mois"]
        if not a_jour.empty:
            return a_jour.min()
    return df["date"].max()

def indicateurs_mois(df: pd.DataFrame, mois: pd.Timestamp) -> pd.Series | None:
    """Comptages et taux d'un mois sur une sélection (comptages additionnés, puis taux recalculés).

    En plus de total() : trains à l'heure, et part des trains PRÉVUS arrivés en retard.
    Renvoie None si la sélection n'a aucune donnée ce mois-là.
    """
    resultat = total(df[df["date"] == mois])
    if resultat is None:
        return None
    resultat["trains_a_l_heure"] = resultat["trains_circules"] - resultat["trains_en_retard"]
    resultat["taux_retard"] = resultat["trains_en_retard"] / resultat["trains_prevus"] * 100
    return resultat

def repartition_par_entite(df_mois: pd.DataFrame, colonne_entite: str) -> pd.DataFrame:
    """Sur un mois, par région ou liaison : part des trains à l'heure, en retard et annulés (en %).

    Les comptages sont additionnés, puis les parts sont calculées sur la somme
    des trois devenirs possibles (à l'heure + en retard + annulés = 100 %).
    Trié de la part à l'heure la plus faible à la plus forte.
    """
    agrege = df_mois.groupby(colonne_entite, as_index=False)[COMPTAGES].sum()
    a_l_heure = agrege["trains_circules"] - agrege["trains_en_retard"]
    base = a_l_heure + agrege["trains_en_retard"] + agrege["trains_annules"]
    return agrege.assign(
        part_a_l_heure=a_l_heure / base * 100,
        part_en_retard=agrege["trains_en_retard"] / base * 100,
        part_annules=agrege["trains_annules"] / base * 100,
    ).sort_values("part_a_l_heure")