"""synthese.py — Synthèse du mois : les indicateurs clés pour le rapport à la direction."""
import streamlit as st

from composants import (
    choix_vue, en_construction, encadre_info, filtre_coches, filtre_mois, filtres_gares, mois_fr, titre_page,
)
from donnees import charger_regularite, donnees_type

titre_page("Synthèse du mois")
df = charger_regularite()

vue = choix_vue(["Grandes lignes", "TER"], cle="synthese_vue")

col_mois, col_1, col_2, col_3 = st.columns(4)
with col_mois:
    mois = filtre_mois(df)

if vue == "Grandes lignes":
    # Intercités OU TGV (jamais les deux), suivis par liaison
    with col_1:
        service = st.selectbox("Service", ["TGV", "Intercités"], key="synthese_service")
    gl_mois = donnees_type(df, service).query("date == @mois")
    if gl_mois.empty:
        dernier = donnees_type(df, service)["date"].max()
        encadre_info(
            f"Aucune donnée {service} pour {mois_fr(mois)}. "
            f"Les dernières données publiées concernent {mois_fr(dernier)}."
        )
    else:
        selection = filtres_gares(gl_mois, cle=f"synthese_{service}", col_depart=col_2, col_arrivee=col_3)
        st.caption(
            f"Sélection : {mois_fr(mois)} · {service} · "
            f"{selection['perimetre'].nunique()} liaison(s) sur {gl_mois['perimetre'].nunique()}"
        )
else:
    # TER : suivi par région
    ter = donnees_type(df, "TER")
    with col_1:
        regions = filtre_coches("Régions", sorted(ter["region"].unique()), cle="synthese_regions")
    st.caption(f"Sélection : {mois_fr(mois)} · {len(regions)} région(s) sur {ter['region'].nunique()}")

en_construction()