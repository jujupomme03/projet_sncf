"""intercites.py — Page Intercités (grandes lignes hors TGV, suivies par liaison)."""

from carte import afficher_carte
from composants import afficher_page

df_type, debut, fin = afficher_page(
    "Intercités",
    "Grandes lignes classiques (hors TGV). Choisir une gare regroupe toutes les "
    "liaisons qui en partent ou qui y arrivent.",
)
afficher_carte(df_type, "Intercités", debut, fin)
