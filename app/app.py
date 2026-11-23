"""
app.py — Point d'entrée du dashboard Streamlit (étape 3 du pipeline).

Lancement : bash run.sh   (ou seul : streamlit run app/app.py)

Déclare les 4 pages et le menu de navigation. Le contenu est dans :
  accueil.py     page d'accueil : question, définitions, fraîcheur des données
  ter.py         page TER
  intercites.py  page Intercités
  tgv.py         page TGV
Blocs partagés : composants.py (filtres, KPI, évolution), carte.py, donnees.py
"""

import streamlit as st

st.set_page_config(page_title="Régularité des trains SNCF", page_icon="🚆", layout="wide")

pages = [
    st.Page("accueil.py", title="Accueil", icon="🏠", default=True),
    st.Page("ter.py", title="TER", icon="🚆"),
    st.Page("intercites.py", title="Intercités", icon="🚄"),
    st.Page("tgv.py", title="TGV", icon="🚅"),
]
st.navigation(pages).run()
