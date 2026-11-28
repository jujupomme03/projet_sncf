"""
app.py — Point d'entrée du dashboard Streamlit (étape 3 du pipeline).

Lancement : bash run.sh   (ou seul : streamlit run src/app.py)

Déclare les pages et le menu de navigation. Organisation :
  pages/         une page = un fichier (accueil, ter, intercites, tgv)
  donnees.py     chargement des données et calculs partagés
  composants.py  blocs réutilisables (filtres, KPI, évolution)
  carte.py       carte des régions / gares
"""

import streamlit as st

st.set_page_config(page_title="Régularité des trains SNCF", page_icon="🚆", layout="wide")

pages = [
    st.Page("pages/accueil.py", title="Accueil", icon="🏠", default=True),
    st.Page("pages/ter.py", title="TER", icon="🚆"),
    st.Page("pages/intercites.py", title="Intercités", icon="🚄"),
    st.Page("pages/tgv.py", title="TGV", icon="🚅"),
]
st.navigation(pages).run()