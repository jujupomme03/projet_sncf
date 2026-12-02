"""tableau.py — Données : tableau agrégé sur la période, filtrable, et export Excel."""
import streamlit as st

from composants import afficher_tableau, choix_vue, filtre_coches, filtre_periode, filtres_gares, titre_page
from donnees import charger_regularite, donnees_type, mois_par_defaut

titre_page("Données")
df = charger_regularite()

vue = choix_vue(["Grandes lignes", "TER"], cle="tableau_vue")
colonnes = st.columns([1.6, 1, 1.25, 1.25])

if vue == "Grandes lignes":
    with colonnes[1]:
        service = st.selectbox("Service", ["TGV", "Intercités"], key="tableau_service")
else:
    service = "TER"

df_service = donnees_type(df, service)
with colonnes[0]:
    debut, fin = filtre_periode(df_service, fin_defaut=mois_par_defaut(df), cle=f"tableau_periode_{service}")
lignes = df_service[df_service["date"].between(debut, fin)]
nb_total = lignes["perimetre"].nunique()   # liaisons (ou régions) présentes sur la période

if service == "TER":
    with colonnes[1]:
        regions = filtre_coches("Régions", sorted(lignes["region"].unique()), cle="tableau_regions")
    lignes = lignes[lignes["region"].isin(regions)]
else:
    lignes = filtres_gares(lignes, cle=f"tableau_{service}", col_depart=colonnes[2], col_arrivee=colonnes[3])

afficher_tableau(lignes, service, nb_total)