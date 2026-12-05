"""geographie.py — Carte : liaisons Intercités / TGV sur leur tracé réel, régions pour le TER, sur un mois donné."""
import streamlit as st

from carte import MODES, afficher_carte
from composants import alerte_donnees_absentes, choix_onglets, choix_vue, filtre_coches, filtre_mois, titre_page
from donnees import charger_regularite, donnees_type

titre_page("Carte")
df = charger_regularite()

vue = choix_vue(["Grandes lignes", "TER"], cle="carte_vue")

col_mois, col_service, col_gares, _ = st.columns(4)
with col_mois:
    mois = filtre_mois(df)
if vue == "Grandes lignes":
    # Intercités OU TGV (jamais les deux : leurs seuils de retard diffèrent)
    with col_service:
        service = st.selectbox("Service", ["TGV", "Intercités"], key="carte_service")
else:
    service = "TER"

df_service = donnees_type(df, service)
lignes_mois = df_service[df_service["date"] == mois]
if lignes_mois.empty:
    alerte_donnees_absentes(service, mois, df_service)
else:
    gares_choisies = None
    if service != "TER":
        # Gares desservies ce mois-ci : une liaison s'affiche si l'une de ses deux gares est cochée
        gares = sorted(set(lignes_mois["gare_depart"]) | set(lignes_mois["gare_arrivee"]))
        with col_gares:
            gares_choisies = filtre_coches("Gares", gares, cle=f"carte_gares_{service}")
        if len(gares_choisies) == len(gares):
            gares_choisies = None   # tout est coché : pas de filtre
    mode = choix_onglets("Indicateur", MODES, cle="carte_indicateur")
    afficher_carte(df_service, service, mois, mode, gares_choisies)
