"""tgv.py — Page TGV (suivis par liaison, nationales et internationales)."""

from carte import afficher_carte
from composants import afficher_page

df_type, debut, fin = afficher_page(
    "TGV",
    "Trains à grande vitesse, liaisons nationales et internationales. Choisir une "
    "gare regroupe toutes les liaisons qui en partent ou qui y arrivent.",
)
afficher_carte(df_type, "TGV", debut, fin)

# À venir : causes des retards (data/processed/tgv_causes_retards.csv)
