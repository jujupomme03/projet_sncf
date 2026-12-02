"""
carte.py — Carte des régions (TER) ou des gares (Intercités, TGV).

Partie Justine. La fonction est déjà appelée par les 3 pages : il suffit
de remplir son contenu, sans toucher aux pages.

Attention : les données actuelles n'ont pas de coordonnées GPS. Il faudra
collecter un jeu supplémentaire (ex. liste des gares SNCF avec latitude /
longitude, ou un fond de carte des régions) à l'étape 1, puis le préparer
à l'étape 2.
"""

import pandas as pd
import streamlit as st


def afficher_carte(df_type: pd.DataFrame, type_train: str, debut: pd.Timestamp, fin: pd.Timestamp) -> None:
    """Affiche la carte d'un type de train sur la période choisie.

    df_type : lignes de ce type de train (table de base, déjà filtrée)
    debut, fin : période choisie par l'utilisateur dans les filtres de la page

    Pour l'instant, n'affiche rien : la page s'arrête après le graphique d'évolution.
    """
    # À COMPLÉTER (Justine) : st.subheader("Carte") puis la carte
