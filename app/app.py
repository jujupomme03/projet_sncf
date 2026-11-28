"""
app.py — Point d'entrée du dashboard Streamlit (étape 3 du pipeline).

Lancement : bash run.sh   (ou seul : streamlit run app/app.py)

Déclare les pages et le menu de navigation. Organisation :
  vues/          une page = une question de la direction
  donnees.py     chargement des données et calculs partagés
  composants.py  blocs réutilisables (filtres, KPI, graphiques)
  carte.py       carte des régions / gares
"""

import streamlit as st

from composants import (
    afficher_en_tete, afficher_etat_sidebar, afficher_pied_de_page, appliquer_style, precharger_donnees,
)

st.set_page_config(page_title="Régularité des trains SNCF", page_icon=":material/train:", layout="wide")

pages = {
    "Rapport": [
        st.Page("vues/synthese.py", title="Synthèse du mois", icon=":material/dashboard:", default=True),
        st.Page("vues/tableau.py", title="Données", icon=":material/table_view:"),
    ],
    "Analyses": [
        st.Page("vues/dynamique.py", title="Dynamique", icon=":material/trending_up:"),
        st.Page("vues/geographie.py", title="Carte", icon=":material/map:"),
        st.Page("vues/tgv_details.py", title="Détails TGV", icon=":material/train:"),
    ],
    "Aide": [
        st.Page("vues/glossaire.py", title="Glossaire et méthodologie", icon=":material/menu_book:"),
    ],
}
appliquer_style()
afficher_en_tete()
precharger_donnees()
afficher_etat_sidebar()
st.navigation(pages).run()
afficher_pied_de_page()
