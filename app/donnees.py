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

# --- Chemins (aucun chemin en dur : même logique que src/preprocess.py) -------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / os.environ.get("PROCESSED_DIR", "data/processed")
FICHIER_REGULARITE = PROCESSED_DIR / "regularite_mensuelle.csv"

COMPTAGES = ["trains_prevus", "trains_circules", "trains_annules", "trains_en_retard"]

# Dimension utilisée pour le filtre de chaque page :
# le TER est publié par région, les Intercités et TGV par liaison (donc par gare).
DIMENSION = {"TER": "region", "Intercités": "gare", "TGV": "gare"}
LIBELLE_DIMENSION = {"region": "Régions", "gare": "Gares"}


# =============================================================================
# CHARGEMENT
# =============================================================================

@st.cache_data
def _lire_csv(chemin: str, date_modification: float) -> pd.DataFrame:
    """Lit le CSV une seule fois (mis en cache).

    date_modification fait partie de la clé du cache : si le pipeline
    régénère le fichier, il est relu automatiquement.
    """
    return pd.read_csv(chemin, parse_dates=["date"])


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
    """
    lignes = df[df["type_train"] == type_train]
    if type_train == "TER":
        lignes = lignes[lignes["region"].notna()]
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
    """Recalcule les taux à partir des comptages (mêmes formules que l'étape 2)."""
    circules = df["trains_circules"]
    return df.assign(
        taux_regularite=((circules - df["trains_en_retard"]) / circules * 100).where(circules > 0),
        taux_annulation=df["trains_annules"] / df["trains_prevus"] * 100,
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
