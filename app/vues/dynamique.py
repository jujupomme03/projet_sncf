"""dynamique.py — Dynamique : tendance dans le temps et saisonnalité."""
import streamlit as st

from composants import (
    afficher_saisonnalite, afficher_tendance, choix_onglets, choix_vue, filtre_coches, filtre_periode,
    filtres_gares, titre_page,
)
from donnees import charger_regularite, donnees_type

titre_page("Dynamique")
df = charger_regularite()

vue = choix_vue(["Grandes lignes", "TER"], cle="dynamique_vue")
colonnes = st.columns([1.6, 1, 1.25, 1.25])

if vue == "Grandes lignes":
    with colonnes[1]:
        service = st.selectbox("Service", ["TGV", "Intercités"], key="dynamique_service")
else:
    service = "TER"

df_service = donnees_type(df, service)
with colonnes[0]:
    debut, fin = filtre_periode(df_service, fin_defaut=df_service["date"].max(),
                                cle=f"dynamique_periode_{service}", nb_mois=None)
lignes = df_service[df_service["date"].between(debut, fin)]

# df_selection : TOUTES les dates des périmètres choisis. Le lissage sur 12 mois
# a besoin des mois qui précèdent la période ; on coupe à la période après le calcul.
if service == "TER":
    with colonnes[1]:
        regions = filtre_coches("Régions", sorted(lignes["region"].unique()), cle="dynamique_regions")
    df_selection = df_service[df_service["region"].isin(regions)]
else:
    selection = filtres_gares(lignes, cle=f"dynamique_{service}", col_depart=colonnes[2], col_arrivee=colonnes[3])
    df_selection = df_service[df_service["perimetre"].isin(selection["perimetre"])]

indicateur = choix_onglets("Indicateur", ["Régularité", "En retard", "Annulés"], cle="dynamique_indicateur")

afficher_tendance(df_selection, debut, fin, indicateur)
st.markdown('<div class="rf-espace"></div>', unsafe_allow_html=True)
afficher_saisonnalite(df_selection, debut, fin, indicateur)