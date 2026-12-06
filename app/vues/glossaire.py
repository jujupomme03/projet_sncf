"""glossaire.py — Glossaire et méthodologie : retard et annulation, indicateurs et calculs, carte."""

import streamlit as st

from carte import EVOLUTION_FORTE, EVOLUTION_STABLE, VOLUME_MIN
from composants import encadre_info, titre_page


def _nombre(valeur: float) -> str:
    """1.0 → « 1 » ; 2.5 → « 2,5 »."""
    return f"{valeur:g}".replace(".", ",")


titre_page("Glossaire et méthodologie")

# --- 1. Train en retard et annulation ----------------------------------------
with st.container(key="carte-glossaire-retard"):
    st.markdown(
        '<div class="rf-graph-titre">Train en retard et annulation, selon le service</div>',
        unsafe_allow_html=True,
    )
    st.markdown("""
| | TGV | Intercités | TER |
|---|---|---|---|
| **Train en retard** | retard à l'arrivée de plus de **5 min** (trajet de moins de 1 h 30), **10 min** (1 h 30 à 3 h) ou **15 min** (plus de 3 h) | même règle que le TGV | retard à l'arrivée de plus de **5 min**, quel que soit le trajet |
| **Mesuré** | au terminus | au terminus | à l'arrivée |
| **Train annulé** | train programmé qui n'a pas circulé | train supprimé, totalement ou partiellement | train supprimé, totalement ou partiellement |
| **Non compté** | — | train supprimé **avant 16 h la veille** | train supprimé **avant 16 h la veille** |
| **Suivi par** | liaison (nationales uniquement) | liaison (sélection de trains définie par l'AQST) | région actuelle (anciennes régions additionnées) |
""")
    encadre_info(
        "Les seuils de retard n'étant pas les mêmes, la régularité du TER ne se compare pas "
        "directement à celle du TGV ou des Intercités."
    )

st.markdown('<div class="rf-espace"></div>', unsafe_allow_html=True)

# --- 2. Indicateurs et calculs -----------------------------------------------
with st.container(key="carte-glossaire-indicateurs"):
    st.markdown(
        '<div class="rf-graph-titre">Indicateurs et calculs</div>',
        unsafe_allow_html=True,
    )
    encadre_info(
        "<b>Règle d'agrégation, utilisée partout :</b> on additionne d'abord les trains "
        "(liaisons, régions, mois), puis on recalcule les taux. On ne fait jamais la moyenne "
        "de taux : une liaison de 10 trains pèserait autant qu'une liaison de 1 000."
    )
    st.markdown("""
| Indicateur | Définition | Calcul |
|---|---|---|
| **Trains prévus** | trains programmés dans le mois | publié par la SNCF |
| **Trains circulés** | trains qui ont réellement roulé | publié (TGV : prévus − annulés) |
| **Trains à l'heure** | trains circulés arrivés sans retard | circulés − en retard |
| **Régularité (%)** | indicateur officiel SNCF | à l'heure ÷ circulés × 100 |
| **En retard (%)** | part des trains prévus arrivés en retard | en retard ÷ prévus × 100 |
| **Annulés (%)** | part des trains prévus annulés | annulés ÷ prévus × 100 |
| **Part à l'heure (classement)** | part des trains sans aucun problème, retards **et** annulations comptés | à l'heure ÷ (à l'heure + en retard + annulés) × 100 |
| **M-1 / N-1** | comparaison au mois précédent et au même mois de l'année précédente | sur les **mêmes** liaisons ou régions ; écart en points pour un taux, en % pour un volume |
| **Tendance lissée sur 12 mois** | tendance sans l'effet des saisons | trains additionnés sur les 12 derniers mois, puis taux recalculé |
| **Retard moyen (TGV)** | retard moyen à l'arrivée des trains en retard, en minutes | moyenne des liaisons pondérée par leur nombre de trains en retard |
| **Retards > 30 / > 60 min (TGV)** | part des trains en retard arrivés avec plus de 30 / 60 min de retard | plus de 30 (ou 60) min ÷ trains en retard × 100 |
| **Causes des retards (TGV)** | répartition des causes des retards de **plus de 15 min** | % de chaque liaison pondéré par son nombre de retards de plus de 15 min |
| **Durée des retards (TGV)** | répartition des trains en retard par tranche | moins de 15 min = en retard − plus de 15 min ; 15 à 30 = plus de 15 − plus de 30 ; etc. |
""")

st.markdown('<div class="rf-espace"></div>', unsafe_allow_html=True)

# --- 3. La carte (seuils lus dans config.env, via carte.py) -------------------
stable, forte = _nombre(EVOLUTION_STABLE), _nombre(EVOLUTION_FORTE)
with st.container(key="carte-glossaire-carte"):
    st.markdown('<div class="rf-graph-titre">La carte</div>', unsafe_allow_html=True)
    st.markdown(f"""
| Indicateur | Définition |
|---|---|
| **Fiabilité du mois** | part des trains **prévus** arrivés à l'heure (retards et annulations comptés), comparée à tous les mois du même service depuis le début des données : **Très mauvaise** = parmi les 10 % de mois les plus bas, **Mauvaise** = 10 à 35 %, **Moyenne** = 35 à 65 %, **Bonne** = 65 à 90 %, **Très bonne** = parmi les 10 % les plus hauts |
| **Évolution sur un an** | écart, en points, de cette même part avec le même mois un an plus tôt, sur la même liaison ou région : **Stable** à moins de {stable} pt d'écart, **Forte** amélioration ou dégradation à {forte} pt ou plus |
| **Non classée** (gris) | moins de **{VOLUME_MIN} trains prévus** dans le mois : sur si peu de trains, deux ou trois retards suffisent à changer de catégorie |
| **Liaison** | les deux sens de circulation regroupés (Paris → Lyon et Lyon → Paris forment une seule ligne) |
""")
    encadre_info(
        "<b>Méthode et limites.</b> Les données donnent seulement la gare de départ et la gare "
        "d'arrivée : les tracés sont <b>reconstitués</b> sur le réseau ferré réel (itinéraire le plus "
        "rapide pour le TGV, le plus direct hors lignes à grande vitesse pour les Intercités). "
        "Un train réel peut passer ailleurs. Sur les voies communes, la liaison la <b>plus courte</b> "
        "est dessinée au-dessus. Enfin, la régularité est publiée <b>par liaison</b> : les données ne "
        "disent pas <b>où</b>, sur le trajet, un retard s'est produit."
    )
