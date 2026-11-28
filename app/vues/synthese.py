"""synthese.py — Synthèse du mois : les indicateurs clés pour le rapport à la direction."""
import streamlit as st

from composants import (
    afficher_classement, afficher_donut, afficher_tuiles, choix_vue, encadre_info, filtre_coches,
    filtre_mois, filtres_gares, mois_fr, titre_page,
)
from donnees import charger_regularite, donnees_type

titre_page("Synthèse du mois")
df = charger_regularite()

vue = choix_vue(["Grandes lignes", "TER"], cle="synthese_vue")

col_mois, col_1, col_2, col_3 = st.columns(4)
with col_mois:
    mois = filtre_mois(df)

df_selection = None   # toutes les dates de la sélection (pour comparer à M-1 et N-1)
if vue == "Grandes lignes":
    # Intercités OU TGV (jamais les deux), suivis par liaison
    with col_1:
        service = st.selectbox("Service", ["TGV", "Intercités"], key="synthese_service")
    df_service = donnees_type(df, service)
    gl_mois = df_service[df_service["date"] == mois]
    if gl_mois.empty:
        encadre_info(
            f"Aucune donnée {service} pour {mois_fr(mois)}. "
            f"Les dernières données publiées concernent {mois_fr(df_service['date'].max())}."
        )
    else:
        selection = filtres_gares(gl_mois, cle=f"synthese_{service}", col_depart=col_2, col_arrivee=col_3)
        # Mêmes liaisons pour M-1 et N-1 : comparaison à périmètre constant
        df_selection = df_service[df_service["perimetre"].isin(selection["perimetre"])]
        detail = f"{selection['perimetre'].nunique()} liaison(s) sur {gl_mois['perimetre'].nunique()}"
        classement = dict(df_mois=selection, colonne="perimetre", max_barres=10,
                          titre="Les 10 liaisons les moins régulières")
else:
    # TER : suivi par région
    ter = donnees_type(df, "TER")
    with col_1:
        regions = filtre_coches("Régions", sorted(ter["region"].unique()), cle="synthese_regions")
    df_selection = ter[ter["region"].isin(regions)]
    detail = f"{len(regions)} région(s) sur {ter['region'].nunique()}"
    classement = dict(df_mois=ter[ter["date"] == mois], colonne="region", mises_en_avant=regions,
                      titre="Régions, de la moins à la plus régulière")

if df_selection is not None:
    afficher_tuiles(df_selection, mois, detail)
    st.markdown('<div class="rf-espace"></div>', unsafe_allow_html=True)
    col_gauche, col_droite = st.columns([2, 3], gap="large")
    with col_gauche:
        afficher_donut(df_selection, mois)
    with col_droite:
        afficher_classement(**classement)