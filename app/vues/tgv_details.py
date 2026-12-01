"""tgv_details.py — Détails TGV : causes et durée des retards."""
import streamlit as st

from composants import (
    afficher_donut_causes, afficher_durees, afficher_tuiles_retards, alerte_donnees_absentes,
    filtre_mois, filtres_gares, titre_page,
)
from donnees import charger_regularite, charger_retards_tgv

titre_page("Détails TGV")
df = charger_regularite()
retards = charger_retards_tgv()

col_mois, col_depart, col_arrivee, _ = st.columns(4)
with col_mois:
    mois = filtre_mois(df)

retards_mois = retards[retards["date"] == mois]
if retards_mois.empty:
    alerte_donnees_absentes("TGV", mois, retards)
else:
    selection = filtres_gares(retards_mois, cle="tgv_details", col_depart=col_depart, col_arrivee=col_arrivee)
    # Mêmes liaisons pour M-1 et N-1 : comparaison à périmètre constant
    df_selection = retards[retards["perimetre"].isin(selection["perimetre"])]
    detail = f"{selection['perimetre'].nunique()} liaison(s) sur {retards_mois['perimetre'].nunique()}"
    afficher_tuiles_retards(df_selection, mois, detail)

    st.markdown('<div class="rf-espace"></div>', unsafe_allow_html=True)
    col_gauche, col_droite = st.columns([1, 1], gap="large")
    with col_gauche:
        afficher_donut_causes(selection)
    with col_droite:
        afficher_durees(selection)