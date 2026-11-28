"""
glossaire.py — Glossaire et méthodologie : définitions, calculs, sources, fraîcheur des données.

(Contenu repris de l'ancienne page d'accueil, à retravailler.)
"""

import streamlit as st

from composants import mois_fr, titre_page
from donnees import charger_regularite, disponibilite

titre_page("Glossaire et méthodologie", "Définitions, calculs, sources et fraîcheur des données.")
st.write(
    "Quels trains et quelles liaisons sont les plus touchés, et pourquoi ? "
    "Ce tableau de bord suit chaque mois la régularité et les annulations des "
    "**TER**, des **Intercités** et des **TGV**, à partir des données ouvertes de la SNCF."
)

st.subheader("Comment lire ce tableau de bord")
st.markdown(
    "- **TER** : trains régionaux, suivis par région.\n"
    "- **Intercités** : grandes lignes hors TGV, suivies par liaison (gare de départ → gare d'arrivée).\n"
    "- **TGV** : suivis par liaison, avec les causes des retards."
)

# ---------------------------------------------------------------------------
# À COMPLÉTER (Justine) : définitions et explications
#   - qu'est-ce qu'un train « en retard » pour chaque type (seuils de minutes)
#   - régularité, annulation, trains prévus / circulés
#   - sources des données, limites
# ---------------------------------------------------------------------------

# --- Fraîcheur des données (calculée automatiquement) -------------------------
st.subheader("Fraîcheur des données")
dispo = disponibilite(charger_regularite())
st.dataframe(
    {
        "Type de train": list(dispo.index),
        "Premier mois": [mois_fr(d) for d in dispo["debut"]],
        "Dernier mois": [mois_fr(d) for d in dispo["fin"]],
    },
    hide_index=True,
)
en_retard = dispo[dispo["mois_de_retard"] >= 2]
for type_train, ligne in en_retard.iterrows():
    st.warning(
        f"**{type_train}** : la SNCF publie ces données avec retard. Elles s'arrêtent "
        f"en {mois_fr(ligne['fin'])}, soit {ligne['mois_de_retard']} mois avant les autres types de train. "
        "Les comparaisons sur les derniers mois sont donc à prendre avec prudence."
    )
