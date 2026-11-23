"""ter.py — Page TER (trains régionaux, suivis par région)."""

from carte import afficher_carte
from composants import afficher_page

df_type, debut, fin = afficher_page(
    "TER",
    "Trains express régionaux, suivis région par région. Les anciennes régions "
    "(avant la réforme de 2016) sont rattachées à la région actuelle.",
)
afficher_carte(df_type, "TER", debut, fin)
