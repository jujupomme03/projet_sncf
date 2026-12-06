"""
carte.py — Carte de la régularité (page « Carte »).

  - Intercités et TGV : chaque liaison est dessinée sur son tracé réel (voies
    ferrées), les deux sens regroupés ; épaisseur = nombre de trains prévus ;
  - TER : publié par région seulement, donc carte des régions.

Voies communes : plusieurs liaisons empruntent souvent les mêmes voies (ex. une
quinzaine sur la LGV Paris–Lyon). Sur la carte, on voit la liaison du dessus (la
moins bonne). Un clic sur une liaison donne l'état de TOUTES celles qui passent
par ses voies : elles restent en couleur sur la carte (les autres s'estompent),
la liaison cliquée est redessinée par-dessus, et elles sont classées sous la carte.

Deux indicateurs au choix pour la couleur :
  - « Fiabilité du mois » : de « Très mauvaise » (rouge foncé) à « Très bonne »
    (vert foncé), même principe que la colonne categorie_fiabilite de la table de
    base : part des trains PRÉVUS arrivés à l'heure, comparée à tous les mois du
    même type de train ;
  - « Évolution sur un an » : écart, en points, de cette même part avec le même
    mois un an plus tôt, de « Forte dégradation » (rouge) à « Forte amélioration » (vert foncé).
Une liaison de moins de CLASSEMENT_VOLUME_MIN trains prévus n'est pas classée
(gris clair) : sur si peu de trains, deux ou trois retards suffisent à changer de catégorie.

Données : fichiers carte_* de data/processed/, préparés par src/preparer_carte.py
(étape 2 bis du pipeline). Fond de carte : CARTO, fourni par Streamlit (sans clé).
"""

import hashlib
import json
import math
from collections import defaultdict

import numpy as np
import pandas as pd
import pydeck as pdk
import streamlit as st

from composants import afficher_classement, afficher_tuiles, encadre_info, entier, mois_fr, pct
from donnees import COMPTAGES, CONFIG, PROCESSED_DIR

FICHIER_LIAISONS = PROCESSED_DIR / "carte_liaisons.json"
FICHIER_TRONCONS = PROCESSED_DIR / "carte_troncons.json"
FICHIER_GARES = PROCESSED_DIR / "carte_gares.csv"
FICHIER_REGIONS = PROCESSED_DIR / "carte_regions.json"

# --- Indicateurs, classes et couleurs -----------------------------------------
MODES = ["Fiabilité du mois", "Évolution sur un an"]
CATEGORIES = ["Très mauvaise", "Mauvaise", "Moyenne", "Bonne", "Très bonne"]
EVOLUTIONS = ["Forte dégradation", "Dégradation", "Stable", "Amélioration", "Forte amélioration"]
# Échelle du pire au meilleur : rouge, orange, jaune, vert clair, vert foncé (tons sobres).
# Vérifié : classes voisines distinctes, avec et sans daltonisme (légende et infobulle nomment la classe).
PALETTE = ["#9E2A2B", "#D9622B", "#D8B13F", "#62A87F", "#1C5F3E"]
COULEURS = {**dict(zip(CATEGORIES, PALETTE)), **dict(zip(EVOLUTIONS, PALETTE))}
GRIS_NON_CLASSE = "#BDB5BB"     # liaison non classée (plus clair que « Moyenne »)
GRIS_SANS_DONNEES = "#DAD3D8"   # région sans données

# Seuils (config.env) : même volume minimal que les classements de la page Synthèse
VOLUME_MIN = int(CONFIG.get("CLASSEMENT_VOLUME_MIN", 50))
EVOLUTION_STABLE = float(CONFIG.get("CARTE_EVOLUTION_STABLE", 1))
EVOLUTION_FORTE = float(CONFIG.get("CARTE_EVOLUTION_FORTE", 5))

# Épaisseur des lignes (pixels) : proportionnelle à la racine du nombre de trains,
# plafonnée pour que les lignes chargées ne deviennent pas trop épaisses
LARGEUR_MIN, LARGEUR_MAX = 2.5, 2.5   # épaisseur unique (pixels)
LISERE = 2.5   # liseré blanc autour des lignes (pixels)

# Voies communes : comptées à partir de 10 km (on ignore les quelques kilomètres
# partagés à l'approche d'une même gare)
VOIES_COMMUNES_MIN_KM = 10
# Après un clic : liaisons non concernées estompées (opacité sur 255)
ALPHA_ESTOMPE = 60
ALPHA_LIGNES = 190   # légère transparence des liaisons (sur 255) : les lignes superposées se devinent

# Vue de départ : la France métropolitaine entière. Zoom maximal : échelle régionale
# (1 pixel ≈ 200 m), cohérent avec la précision des tracés (SIMPLIFICATION_M de l'étape 2 bis).
VUE_FRANCE = pdk.ViewState(latitude=46.6, longitude=2.6, zoom=5.0, min_zoom=4, max_zoom=9)
HAUTEUR_CARTE = 640

# Attention : pydeck lit tout texte passé à une couche comme une formule (« pixels »
# devient « @@=pixels », illisible pour la carte). pdk.types.String = texte brut.
PIXELS = pdk.types.String("pixels")

# Infobulle : la mise en forme est ICI. Les champs {…} ne contiennent que du texte
# (Streamlit les échappe) et doivent exister dans chaque objet survolable.
INFOBULLE = {
    "html": (
        '<div style="font-family:Montserrat,sans-serif;font-weight:700;font-size:13px;'
        'margin-bottom:4px">{titre}</div>'
        '<div><span style="color:{pastille};font-size:15px">■</span> {ligne1}</div>'
        "<div>{ligne2}</div><div>{ligne3}</div>"
        '<div style="color:#7A6A76;font-size:12px;margin-top:4px">{ligne4}</div>'
    ),
    "style": {
        "backgroundColor": "#FFFFFF", "color": "#1F1F1F", "fontSize": "13px", "lineHeight": "1.5",
        "padding": "10px 12px", "borderRadius": "8px", "border": "1px solid #EADFE7",
        "boxShadow": "0 2px 10px rgba(130, 39, 111, 0.15)", "maxWidth": "360px",
    },
}


def _rgba(couleur: str, alpha: int = 255) -> list[int]:
    """« #B1011C » → [177, 1, 28, alpha] (format des couleurs de pydeck)."""
    couleur = couleur.lstrip("#")
    return [int(couleur[i:i + 2], 16) for i in (0, 2, 4)] + [alpha]


def _nombre(valeur: float) -> str:
    """1.0 → « 1 » ; 2.5 → « 2,5 » (pour les seuils affichés dans la légende)."""
    return f"{valeur:g}".replace(".", ",")


def _ecart_pt(ecart: float) -> str:
    """Écart en points, signé : « +1,2 pt », « -3,4 pt »."""
    return f"{ecart:+.1f} pt".replace(".", ",")


def _distance_km(x0: float, y0: float, x1: float, y1: float) -> float:
    """Distance entre deux points proches (approximation plane, précise à < 1 %)."""
    return math.hypot((x1 - x0) * 111.32 * math.cos(math.radians((y0 + y1) / 2)), (y1 - y0) * 110.574)


# =============================================================================
# CHARGEMENT
# =============================================================================

@st.cache_data(show_spinner=False)
def _lire_json(chemin: str, date_modification: float):
    """Lit un fichier JSON une seule fois (relu si le pipeline le régénère)."""
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


@st.cache_data(show_spinner=False)
def _lire_gares(chemin: str, date_modification: float) -> pd.DataFrame:
    return pd.read_csv(chemin).set_index("gare")


@st.cache_data(show_spinner=False)
def _lire_troncons(chemin: str, date_modification: float) -> tuple[dict[str, list], dict[str, float]]:
    """Géométrie et longueur (km) de chaque tronçon de voie emprunté par une liaison."""
    with open(chemin, encoding="utf-8") as f:
        geometries = json.load(f)
    longueurs = {identifiant: sum(_distance_km(*a, *b) for a, b in zip(points, points[1:]))
                 for identifiant, points in geometries.items()}
    return geometries, longueurs


def charger_fonds_de_carte() -> tuple[list, tuple[dict, dict], pd.DataFrame, list] | None:
    """Liaisons, tronçons (géométries, longueurs), gares et régions ; None si l'étape 2 bis n'a pas tourné."""
    fichiers = (FICHIER_LIAISONS, FICHIER_TRONCONS, FICHIER_GARES, FICHIER_REGIONS)
    if not all(f.is_file() for f in fichiers):
        return None
    return (
        _lire_json(str(FICHIER_LIAISONS), FICHIER_LIAISONS.stat().st_mtime),
        _lire_troncons(str(FICHIER_TRONCONS), FICHIER_TRONCONS.stat().st_mtime),
        _lire_gares(str(FICHIER_GARES), FICHIER_GARES.stat().st_mtime),
        _lire_json(str(FICHIER_REGIONS), FICHIER_REGIONS.stat().st_mtime),
    )


# =============================================================================
# CALCULS
# =============================================================================

def seuils_fiabilite(df_service: pd.DataFrame) -> list[float]:
    """Seuils entre catégories de fiabilité, retrouvés dans la table de base.

    L'étape 2 classe chaque mois selon taux_sans_probleme (centiles du type de
    train). Le seuil d'une catégorie = la plus petite valeur classée dedans :
    on applique ainsi la même règle, sans recopier les centiles ici.
    """
    minimums = df_service.groupby("categorie_fiabilite")["taux_sans_probleme"].min()
    return [minimums[c] for c in CATEGORIES[1:] if c in minimums.index]


def categorie(valeur: float, seuils: list[float]) -> str | None:
    if pd.isna(valeur):
        return None
    return CATEGORIES[sum(valeur >= seuil for seuil in seuils)]


def classe_evolution(ecart: float) -> str | None:
    """Écart sur un an (en points) → classe, selon CARTE_EVOLUTION_STABLE et _FORTE."""
    if pd.isna(ecart):
        return None
    if ecart <= -EVOLUTION_FORTE:
        return EVOLUTIONS[0]
    if ecart <= -EVOLUTION_STABLE:
        return EVOLUTIONS[1]
    if ecart < EVOLUTION_STABLE:
        return EVOLUTIONS[2]
    if ecart < EVOLUTION_FORTE:
        return EVOLUTIONS[3]
    return EVOLUTIONS[4]


def agreger_par(lignes: pd.DataFrame, cles: list[str]) -> pd.DataFrame:
    """Additionne les trains par groupe (liaison, région...), puis recalcule les taux."""
    groupes = lignes.groupby(cles, as_index=False)[COMPTAGES + ["trains_a_l_heure"]].sum()
    circules, prevus = groupes["trains_circules"], groupes["trains_prevus"]
    return groupes.assign(
        taux_regularite=(groupes["trains_a_l_heure"] / circules * 100).where(circules > 0),
        taux_annulation=groupes["trains_annules"] / prevus * 100,
        taux_sans_probleme=groupes["trains_a_l_heure"] / prevus * 100,
    )


def comparer_et_classer(lignes_mois: pd.DataFrame, lignes_n1: pd.DataFrame, cles: list[str],
                        seuils: list[float]) -> pd.DataFrame:
    """Chiffres du mois, comparaison au même mois un an plus tôt, et classes des deux indicateurs.

    Pas de classe (None) si moins de VOLUME_MIN trains prévus : ce mois-ci pour la
    fiabilité ; ce mois-ci OU un an plus tôt pour l'évolution.
    """
    groupes = agreger_par(lignes_mois, cles)
    if lignes_n1.empty:
        groupes = groupes.assign(prevus_n1=np.nan, sans_probleme_n1=np.nan)
    else:
        n1 = agreger_par(lignes_n1, cles)[cles + ["trains_prevus", "taux_sans_probleme"]]
        groupes = groupes.merge(
            n1.rename(columns={"trains_prevus": "prevus_n1", "taux_sans_probleme": "sans_probleme_n1"}),
            on=cles, how="left",
        )
    volume_ok = groupes["trains_prevus"] >= VOLUME_MIN
    evolution_ok = volume_ok & (groupes["prevus_n1"] >= VOLUME_MIN)
    groupes = groupes.assign(evolution=groupes["taux_sans_probleme"] - groupes["sans_probleme_n1"])
    return groupes.assign(
        categorie=[categorie(v, seuils) if ok else None for v, ok in zip(groupes["taux_sans_probleme"], volume_ok)],
        classe_evolution=[classe_evolution(e) if ok else None for e, ok in zip(groupes["evolution"], evolution_ok)],
    )


def avec_paire(lignes: pd.DataFrame) -> pd.DataFrame:
    """Ajoute gare_a / gare_b : les deux gares d'une liaison dans l'ordre alphabétique (sens confondus)."""
    paires = np.sort(lignes[["gare_depart", "gare_arrivee"]].to_numpy(dtype=str), axis=1)
    return lignes.assign(gare_a=paires[:, 0], gare_b=paires[:, 1])


def composantes(gare: str) -> list[str]:
    """« ALBI/RODEZ » → [« ALBI », « RODEZ »] (même règle que l'étape 2 bis)."""
    return [partie.strip() for partie in gare.split("/") if partie.strip()]


def largeur(prevus: float, maximum: float) -> float:
    """Épaisseur d'une ligne (pixels) selon son nombre de trains prévus."""
    if maximum <= 0:
        return LARGEUR_MIN
    return round(LARGEUR_MIN + (LARGEUR_MAX - LARGEUR_MIN) * math.sqrt(prevus / maximum), 1)


def valeurs_legende_epaisseur(maximum: float) -> list[int]:
    """Trois nombres ronds de trains pour illustrer les épaisseurs (ex. 200, 500, 2 000)."""
    ronds = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000]
    valeurs = []
    for part in (0.1, 0.35, 1.0):
        valeur = max([r for r in ronds if r <= maximum * part] or [ronds[0]])
        if valeur not in valeurs:
            valeurs.append(valeur)
    return valeurs


# --- Voies communes ------------------------------------------------------------

def usagers_par_troncon(relations: pd.DataFrame, traces: dict) -> dict[str, list[str]]:
    """Tronçon de voie → liaisons affichées qui l'empruntent (itinéraires de l'étape 2 bis)."""
    usagers = defaultdict(list)
    for a, b in zip(relations["gare_a"], relations["gare_b"]):
        trace = traces.get((a, b))
        if trace is None:
            continue
        for troncon in dict.fromkeys(t for branche in trace["troncons"] for t in branche):
            usagers[troncon].append(f"{a} ↔ {b}")
    return usagers


def calculer_voies_communes(usagers: dict[str, list[str]],
                            longueurs: dict[str, float]) -> dict[str, list[tuple[str, float]]]:
    """Pour chaque liaison, les autres liaisons qui passent par les mêmes voies.

    Renvoie liaison → [(autre liaison, km de voies communes)], des plus longues aux
    plus courtes, à partir de VOIES_COMMUNES_MIN_KM.
    """
    communs = defaultdict(lambda: defaultdict(float))
    for troncon, liaisons in usagers.items():
        if len(liaisons) > 1:
            km = longueurs.get(troncon, 0.0)
            for x in liaisons:
                for y in liaisons:
                    if x != y:
                        communs[x][y] += km
    return {
        x: sorted(((y, km) for y, km in autres.items() if km >= VOIES_COMMUNES_MIN_KM), key=lambda c: -c[1])
        for x, autres in communs.items()
    }


# =============================================================================
# TEXTES DES INFOBULLES
# =============================================================================

def textes_indicateur(g: dict, mode: str, mois: pd.Timestamp, precision: str = "") -> dict:
    """Pastille de couleur et lignes 1 à 3 de l'infobulle, selon l'indicateur choisi.

    precision : ajoutée après le nombre de trains (ex. « , deux sens confondus »).
    """
    mois_n1 = mois - pd.DateOffset(years=1)
    a_l_heure = pct(g["taux_sans_probleme"])
    regularite = pct(g["taux_regularite"]) if pd.notna(g["taux_regularite"]) else "–"
    trains = f"{entier(g['trains_prevus'])} trains prévus en {mois_fr(mois)}{precision}"
    trop_peu = f"Non classée : moins de {VOLUME_MIN} trains prévus ce mois-ci"

    if mode == MODES[0]:   # Fiabilité du mois
        classe = g["categorie"]
        ligne1 = (f"Fiabilité {classe.lower()} : {a_l_heure} des trains prévus à l'heure"
                  if pd.notna(classe) else trop_peu)
        return {"pastille": COULEURS.get(classe, GRIS_NON_CLASSE), "ligne1": ligne1,
                "ligne2": f"Régularité {regularite} · annulés {pct(g['taux_annulation'])}", "ligne3": trains}

    # Évolution sur un an
    classe = g["classe_evolution"]
    if pd.notna(classe):
        ligne1 = f"{classe} : {_ecart_pt(g['evolution'])} sur un an"
    elif g["trains_prevus"] < VOLUME_MIN:
        ligne1 = trop_peu
    elif pd.isna(g["prevus_n1"]):
        ligne1 = f"Pas de comparaison : aucune donnée en {mois_fr(mois_n1)}"
    else:
        ligne1 = f"Non classée : moins de {VOLUME_MIN} trains prévus en {mois_fr(mois_n1)}"
    if pd.notna(g["sans_probleme_n1"]):
        ligne2 = (f"Trains prévus à l'heure : {pct(g['sans_probleme_n1'])} en {mois_fr(mois_n1)} "
                  f"→ {a_l_heure} en {mois_fr(mois)}")
        trains += f" ({entier(g['prevus_n1'])} un an plus tôt)"
    else:
        ligne2 = f"Trains prévus à l'heure : {a_l_heure} en {mois_fr(mois)}"
    return {"pastille": COULEURS.get(classe, GRIS_NON_CLASSE), "ligne1": ligne1, "ligne2": ligne2, "ligne3": trains}


def classe_active(g: dict, mode: str) -> str | None:
    return g["categorie"] if mode == MODES[0] else g["classe_evolution"]


def _rang(classe: str | None, mode: str) -> int:
    """Gravité d'une classe : -1 non classée, 0 la meilleure, 4 la pire."""
    if pd.isna(classe):
        return -1
    ordre = CATEGORIES if mode == MODES[0] else EVOLUTIONS
    return len(ordre) - 1 - ordre.index(classe)


# =============================================================================
# COUCHES DE LA CARTE
# =============================================================================

def preparer_liaisons(relations: pd.DataFrame, traces: dict, voies_communes: dict, sens: dict,
                      mode: str, mois: pd.Timestamp, maximum: float,
                      focus: set[str] | None = None) -> list:
    """Une « feature » GeoJSON par liaison : son tracé complet, d'une seule couleur.

    sens : (gare_a, gare_b) → [(départ, arrivée, régularité)] pour le détail par sens.
    maximum : plus grand nombre de trains d'une liaison ce mois-ci (échelle des épaisseurs).
    focus : liaisons mises en avant après un clic (les autres sont estompées) ; None = aucune.
    Ordre de dessin : non classées dessous, la pire classe au-dessus (là où les tracés se superposent).
    """
    features = []
    for g in relations.to_dict("records"):
        trace = traces.get((g["gare_a"], g["gare_b"]))
        if trace is None:
            continue
        identifiant = f"{g['gare_a']} ↔ {g['gare_b']}"
        classe = classe_active(g, mode)
        detail_sens = " · ".join(f"{d} → {a} : {pct(t)}" for d, a, t in sens.get((g["gare_a"], g["gare_b"]), []))
        partage = len(voies_communes.get(identifiant, []))
        complements = [
            f"Sur un an : {_ecart_pt(g['evolution'])}." if mode == MODES[0] and pd.notna(g["evolution"]) else "",
            f"Régularité par sens : {detail_sens}." if detail_sens else "",
            f"Tracé : {trace['longueur_km']:.0f} km" + ("" if trace["trace_reel"] else " (approximatif : ligne droite)") + ".",
            f"Voies communes avec {partage} autre(s) liaison(s) : cliquez pour voir leur état."
            if partage else "Cliquez pour le détail.",
        ]
        features.append({
            "type": "Feature",
            "geometry": {"type": "MultiLineString", "coordinates": trace["traces"]},
            "properties": {
                "id": identifiant, "titre": identifiant, **textes_indicateur(g, mode, mois, ", deux sens confondus"),
                "ligne4": " ".join(c for c in complements if c),
                "couleur": _rgba(COULEURS.get(classe, GRIS_NON_CLASSE),
                                 ALPHA_LIGNES if focus is None or identifiant in focus else ALPHA_ESTOMPE),
                "largeur": largeur(g["trains_prevus"], maximum),
                "rang": _rang(classe, mode),
                "longueur": trace["longueur_km"],
            },
        })
    # La plus courte au-dessus : elle ne recouvre qu'une petite portion des voies communes,
    # et les liaisons longues restent visibles là où elles roulent seules.
    # À longueur égale, la moins bonne passe devant.
    features.sort(key=lambda f: (-f["properties"]["longueur"], f["properties"]["rang"]))
    return features


def liseres_troncons(usagers: dict[str, list[str]], geometries: dict[str, list], proprietes: dict[str, dict]) -> list:
    """Liseré blanc sous les lignes, tronçon par tronçon (un tronçon partagé n'est envoyé qu'une fois).

    Largeur : celle de la plus épaisse des liaisons qui l'empruntent, plus LISERE.
    """
    liseres = []
    for troncon, liaisons in usagers.items():
        largeurs = [proprietes[l]["largeur"] for l in liaisons if l in proprietes]
        if largeurs and troncon in geometries:
            liseres.append({"chemin": geometries[troncon], "largeur": max(largeurs) + LISERE})
    return liseres


def mise_en_evidence(traces_choisies: list[dict], couleurs: list[list[int]],
                     epaisseurs: list[float]) -> list[pdk.Layer]:
    """Liaison(s) mises en avant après un clic (une liaison, ou toutes celles d'une gare) :
    redessinées par-dessus les autres, cernées de foncé.

    Couches GeoJSON non cliquables : Streamlit ne les estompe pas pendant une sélection.
    """
    contours, lignes = [], []
    for trace, couleur, epaisseur in zip(traces_choisies, couleurs, epaisseurs):
        geometrie = {"type": "MultiLineString", "coordinates": trace["traces"]}
        contours.append({"type": "Feature", "properties": {"largeur": epaisseur + 4}, "geometry": geometrie})
        lignes.append({"type": "Feature", "properties": {"largeur": epaisseur + 1, "couleur": couleur},
                       "geometry": geometrie})
    return [
        pdk.Layer("GeoJsonLayer", id="evidence_contour", data=contours, stroked=True, filled=False,
                  get_line_color=[31, 31, 31, 200], get_line_width="properties.largeur", line_width_units=PIXELS,
                  line_cap_rounded=True, line_joint_rounded=True, pickable=False),
        pdk.Layer("GeoJsonLayer", id="evidence", data=lignes, stroked=True, filled=False,
                  get_line_color="properties.couleur", get_line_width="properties.largeur",
                  line_width_units=PIXELS, line_cap_rounded=True, line_joint_rounded=True, pickable=False),
    ]


def points_gares(relations: pd.DataFrame, traces: dict, gares: pd.DataFrame,
                 service: str, mois: pd.Timestamp) -> list[dict]:
    """Une gare = un point, avec le nombre de liaisons affichées qui la desservent."""
    gares_du_mois = {}
    for a, b in zip(relations["gare_a"], relations["gare_b"]):
        if (a, b) not in traces:
            continue
        for gare in composantes(a) + composantes(b):
            if gare in gares.index:
                nom = gares.at[gare, "nom_officiel"]
                entree = gares_du_mois.setdefault(
                    nom, {"position": [float(gares.at[gare, "longitude"]), float(gares.at[gare, "latitude"])],
                          "liaisons": set()})
                entree["liaisons"].add(f"{a} ↔ {b}")
    return [
        {"id": nom, "position": g["position"], "titre": nom, "pastille": "transparent",
         "ligne1": f"{len(g['liaisons'])} liaison(s) {service} en {mois_fr(mois)}",
         "ligne2": "", "ligne3": "", "ligne4": "Cliquez pour voir ses liaisons."}
        for nom, g in gares_du_mois.items()
    ]


def couches_liaisons(features: list, liseres: list, gares: list,
                     evidence: list[pdk.Layer] | None = None) -> list[pdk.Layer]:
    """Liseré blanc, liaisons (tracé réel), mise en évidence de la liaison cliquée, et gares."""
    return [
        # Liseré blanc sous les lignes : les sépare du fond de carte et des lignes qui se croisent
        pdk.Layer("PathLayer", id="liseres", data=liseres, get_path="chemin", get_color=[255, 255, 255, 255],
                  get_width="largeur", width_units=PIXELS, cap_rounded=True, joint_rounded=True, pickable=False),
        # Une feature GeoJSON par liaison. Streamlit n'estompe pas ce type de couche pendant une
        # sélection : la mise en avant (liaisons concernées vives, les autres estompées) est faite ici.
        pdk.Layer("GeoJsonLayer", id="liaisons", data=features, stroked=True, filled=False,
                  get_line_color="properties.couleur", get_line_width="properties.largeur",
                  line_width_units=PIXELS, line_cap_rounded=True, line_joint_rounded=True,
                  pickable=True, auto_highlight=True, highlight_color=[31, 31, 31, 110]),
        *(evidence or []),
        pdk.Layer("ScatterplotLayer", id="gares", data=gares, get_position="position",
                  get_radius=5, radius_units=PIXELS, get_fill_color=[255, 255, 255, 255],
                  get_line_color=[60, 60, 60, 255], stroked=True, line_width_min_pixels=1.5,
                  pickable=True, auto_highlight=True, highlight_color=[168, 25, 125, 200]),
    ]


def couches_regions(regions_mois: pd.DataFrame, contours: list, mois: pd.Timestamp, mode: str) -> list[pdk.Layer]:
    """Régions colorées selon l'indicateur du TER (gris clair : pas de données ou non classée)."""
    par_region = {g["region"]: g for g in regions_mois.to_dict("records")}
    polygones = []
    for region in contours:
        nom = region["region"]
        if nom in par_region:
            g = par_region[nom]
            classe = classe_active(g, mode)
            infobulle = {"titre": nom, **textes_indicateur(g, mode, mois), "ligne4": "Cliquez pour le détail."}
            remplissage = _rgba(COULEURS[classe], 215) if pd.notna(classe) else _rgba(GRIS_SANS_DONNEES, 150)
        else:
            infobulle = {"titre": nom, "pastille": "transparent", "ligne1": f"Pas de données TER pour {mois_fr(mois)}",
                         "ligne2": "", "ligne3": "", "ligne4": ""}
            remplissage = _rgba(GRIS_SANS_DONNEES, 150)
        for contour in region["polygones"]:
            polygones.append({"id": nom, "contour": contour, "couleur": remplissage, **infobulle})

    return [pdk.Layer("PolygonLayer", id="regions", data=polygones, get_polygon="contour",
                      get_fill_color="couleur", get_line_color=[255, 255, 255, 255], line_width_min_pixels=1.5,
                      stroked=True, filled=True, pickable=True, auto_highlight=True,
                      highlight_color=[31, 31, 31, 60])]


# =============================================================================
# LÉGENDE ET TABLEAU
# =============================================================================

def _echantillon(fond: str, surface: bool, hauteur: float = 6) -> str:
    """Petit échantillon de légende : trait (ligne) ou carré (région)."""
    if surface:
        return (f'<span style="display:inline-block;width:14px;height:14px;border-radius:3px;'
                f'background:{fond};margin-right:6px;vertical-align:middle"></span>')
    return (f'<span style="display:inline-block;width:28px;height:{hauteur}px;border-radius:3px;'
            f'background:{fond};margin-right:6px;vertical-align:middle"></span>')


def _legende(service: str, mode: str, mois: pd.Timestamp, debut_historique: pd.Timestamp, maximum: float) -> None:
    """Légende des couleurs (et des épaisseurs pour les liaisons) + explication de l'indicateur."""
    surface = service == "TER"
    if mode == MODES[0]:
        libelles = CATEGORIES
    else:
        s, f = _nombre(EVOLUTION_STABLE), _nombre(EVOLUTION_FORTE)
        libelles = [f"Forte dégradation (-{f} pt ou moins)", f"Dégradation (-{f} à -{s} pt)",
                    f"Stable (moins de {s} pt d'écart)", f"Amélioration (+{s} à +{f} pt)",
                    f"Forte amélioration (+{f} pt ou plus)"]
    elements = [f'<span style="margin-right:16px;white-space:nowrap">{_echantillon(c, surface)}{l}</span>'
                for c, l in zip(PALETTE, libelles)]
    if not surface:
        elements.append(f'<span style="white-space:nowrap">{_echantillon(GRIS_NON_CLASSE, False)}Non classée</span>')
    lignes_html = f'<div style="margin:0.5rem 0 0.2rem;font-size:0.88rem;line-height:1.9">{"".join(elements)}</div>'
    st.markdown(lignes_html, unsafe_allow_html=True)

    perimetres = "toutes les régions" if surface else "toutes les liaisons"
    if mode == MODES[0]:
        note = (f"Couleur : part des trains prévus arrivés à l'heure ce mois-ci (retards et annulations comptent), "
                f"comparée à l'historique du {service} : tous les mois de {perimetres} depuis "
                f"{debut_historique.year}. « Très mauvaise » = parmi les 10 % de valeurs les plus basses, "
                f"« Très bonne » = parmi les 10 % les plus hautes.")
    else:
        note = (f"Couleur : écart, en points, de la part des trains prévus arrivés à l'heure entre "
                f"{mois_fr(mois - pd.DateOffset(years=1))} et {mois_fr(mois)}, pour la même "
                f"{'région' if surface else 'liaison (deux sens confondus)'}.")
    if not surface:
        note += (f" Non classée (gris clair) : moins de {VOLUME_MIN} trains prévus"
                 + (" ce mois-ci" if mode == MODES[0] else " sur l'un des deux mois, ou liaison absente un an plus tôt")
                 + ", trop peu pour que la couleur soit fiable. Plusieurs liaisons empruntent souvent les mêmes "
                 "voies (ex. LGV Paris–Lyon) : la plus courte est dessinée au-dessus, et les plus longues restent visibles là où elles roulent seules. Cliquez sur une "
                 "liaison pour voir l'état de toutes celles qui passent par ses voies.")
    st.markdown(f'<div class="rf-graph-note">{note}</div>', unsafe_allow_html=True)


def _tableau(groupes: pd.DataFrame, colonne_nom: str, libelle_nom: str, mode: str) -> pd.DataFrame:
    """Table lisible (vue accessible de la carte), de la moins bonne à la meilleure selon l'indicateur."""
    tri = "taux_sans_probleme" if mode == MODES[0] else "evolution"
    table = groupes.sort_values(tri, na_position="last")
    return pd.DataFrame({
        libelle_nom: table[colonne_nom],
        "Fiabilité": table["categorie"].fillna("non classée"),
        "À l'heure (% des prévus)": table["taux_sans_probleme"].round(1),
        "Sur un an (points)": table["evolution"].round(1),
        "Évolution": table["classe_evolution"].fillna("non classée"),
        "Régularité (%)": table["taux_regularite"].round(1),
        "Annulés (%)": table["taux_annulation"].round(1),
        "Trains prévus": table["trains_prevus"],
    })


# =============================================================================
# AFFICHAGE
# =============================================================================

def afficher_carte(df_service: pd.DataFrame, service: str, mois: pd.Timestamp, mode: str,
                   gares_choisies: list[str] | None = None) -> None:
    """Carte du mois pour un service (TGV, Intercités ou TER), puis détail de l'élément cliqué.

    mode : un des MODES (couleur = fiabilité du mois ou évolution sur un an).
    gares_choisies : Intercités / TGV, liaisons à afficher (celles qui desservent ces gares) ;
    None = toutes.
    """
    fonds = charger_fonds_de_carte()
    if fonds is None:
        encadre_info("Les données de la carte ne sont pas encore prêtes. "
                     "Relancez le pipeline depuis le terminal : <code>bash run.sh</code>")
        return
    traces_json, (geometries, longueurs), gares, contours = fonds
    seuils = seuils_fiabilite(df_service)
    mois_n1 = mois - pd.DateOffset(years=1)
    lignes_mois = df_service[df_service["date"] == mois]
    lignes_n1 = df_service[df_service["date"] == mois_n1]
    nom_indicateur = "Fiabilité" if mode == MODES[0] else f"Évolution sur un an ({mois_fr(mois_n1)} → {mois_fr(mois)})"
    voies_communes = {}

    # Clé de la carte : la sélection repart de zéro quand on change de service, de mois,
    # d'indicateur ou de filtre (sinon le clic mémorisé pourrait viser une autre ligne).
    # Calculée avant de dessiner : elle permet de relire le dernier clic pour le mettre en avant.
    filtre = "toutes" if gares_choisies is None else hashlib.md5("|".join(sorted(gares_choisies)).encode()).hexdigest()[:8]
    cle = f"carte_{service}_{mois:%Y%m}_{MODES.index(mode)}_{filtre}"
    clic = _clic_precedent(cle)

    if service == "TER":
        groupes = comparer_et_classer(lignes_mois, lignes_n1, ["region"], seuils)
        maximum = groupes["trains_prevus"].max()
        couches = couches_regions(groupes, contours, mois, mode)
        titre = f"{nom_indicateur} du TER par région" + (f" · {mois_fr(mois)}" if mode == MODES[0] else "")
    else:
        lignes_mois = avec_paire(lignes_mois)
        lignes_n1 = avec_paire(lignes_n1) if not lignes_n1.empty else lignes_n1
        groupes = comparer_et_classer(lignes_mois, lignes_n1, ["gare_a", "gare_b"], seuils)
        groupes = groupes.assign(liaison=groupes["gare_a"] + " ↔ " + groupes["gare_b"])
        maximum = groupes["trains_prevus"].max()   # avant le filtre : même échelle quel que soit le filtre
        if gares_choisies is not None:
            choisies = set(gares_choisies)
            groupes = groupes[[a in choisies or b in choisies for a, b in zip(groupes["gare_a"], groupes["gare_b"])]]
            if groupes.empty:
                encadre_info("Aucune gare cochée : cochez au moins une gare dans le filtre « Gares ».")
                return
        traces = {(t["gare_a"], t["gare_b"]): t for t in traces_json if t["type_train"] == service}
        sens = {}
        for l in lignes_mois.itertuples():
            if pd.notna(l.taux_regularite):
                sens.setdefault((l.gare_a, l.gare_b), []).append((l.gare_depart, l.gare_arrivee, l.taux_regularite))
        usagers = usagers_par_troncon(groupes, traces)
        voies_communes = calculer_voies_communes(usagers, longueurs)

        # Dernier clic : la liaison cliquée et celles qui passent par ses voies restent en couleur
        # (les autres s'estompent) ; pour une gare, ses liaisons
        liaison_cliquee, focus = _liaison_cliquee(clic), None
        if liaison_cliquee:
            focus = {liaison_cliquee} | {autre for autre, _ in voies_communes.get(liaison_cliquee, [])}
        elif clic.get("gares"):
            noms = set(gares.index[gares["nom_officiel"] == _identifiant(clic["gares"][0])])
            focus = {f"{a} ↔ {b}" for a, b in zip(groupes["gare_a"], groupes["gare_b"])
                     if noms & set(composantes(a) + composantes(b))}
        features = preparer_liaisons(groupes, traces, voies_communes, sens, mode, mois, maximum, focus)
        proprietes = {f["properties"]["id"]: f["properties"] for f in features}
        liseres = liseres_troncons(usagers, geometries, proprietes)

        # Liaison cliquée, ou liaisons de la gare cliquée : redessinées par-dessus, cernées de foncé
        if liaison_cliquee in proprietes:
            choisies = [liaison_cliquee]
        elif clic.get("gares"):
            choisies = sorted(l for l in focus if l in proprietes)
        else:
            choisies = []
        evidence = mise_en_evidence(
            [traces[tuple(l.split(" ↔ "))] for l in choisies],
            [proprietes[l]["couleur"][:3] + [255] for l in choisies],
            [proprietes[l]["largeur"] for l in choisies],
        ) if choisies else None
        couches = couches_liaisons(features, liseres, points_gares(groupes, traces, gares, service, mois), evidence)
        titre = f"{nom_indicateur} des liaisons {service}" + (f" · {mois_fr(mois)}" if mode == MODES[0] else "")
        a_un_trace = [(a, b) in traces for a, b in zip(groupes["gare_a"], groupes["gare_b"])]
        sans_trace = groupes[[not trace for trace in a_un_trace]]

    with st.container(key="carte-geographie"):
        st.markdown(f'<div class="rf-graph-titre">{titre}</div>', unsafe_allow_html=True)
        _legende(service, mode, mois, df_service["date"].min(), maximum)
        deck = pdk.Deck(layers=couches, initial_view_state=VUE_FRANCE, map_style=None, tooltip=INFOBULLE)
        etat = st.pydeck_chart(deck, height=HAUTEUR_CARTE, on_select="rerun", selection_mode="single-object",
                               key=cle, alt=f"Carte de France : {titre}, couleurs de rouge (moins bien) à vert (mieux)")
        objet = "une liaison ou une gare" if service != "TER" else "une région"
        note = (f"Survolez {objet} pour voir ses chiffres ; cliquez dessus pour le détail sous la carte "
                "(bouton « Clear selection », en haut à droite de la carte, pour revenir à la vue d'ensemble).")
        if service != "TER":
            note += (" Tracés reconstitués sur le réseau ferré réel (itinéraire le plus rapide pour le TGV, "
                     "le plus direct pour les Intercités) : un train peut parfois passer ailleurs.")
            if not sans_trace.empty:
                note += f" Liaison(s) sans tracé, absentes de la carte : {', '.join(sans_trace['liaison'])}."
        st.markdown(f'<div class="rf-graph-note">{note}</div>', unsafe_allow_html=True)

    # Vue tableau : les mêmes chiffres, lisibles sans la carte
    with st.expander("Voir les données de la carte"):
        if service == "TER":
            st.dataframe(_tableau(groupes, "region", "Région", mode), hide_index=True, width="stretch")
        else:
            st.dataframe(_tableau(groupes, "liaison", "Liaison (deux sens)", mode), hide_index=True, width="stretch")

    _afficher_detail(etat.selection.objects, df_service, groupes, gares, voies_communes, service, mode, mois)


def _clic_precedent(cle: str) -> dict:
    """Objets cliqués sur la carte, tels que Streamlit les a mémorisés sous la clé de la carte.

    Relu AVANT de dessiner la carte : la liaison (ou la gare) cliquée peut ainsi être mise en avant.
    """
    etat = st.session_state.get(cle)
    try:
        return dict(etat["selection"]["objects"]) if etat is not None else {}
    except (KeyError, TypeError):
        return {}


def _identifiant(objet: dict) -> str:
    """Identifiant d'un objet cliqué (les liaisons sont des features GeoJSON : il est dans « properties »)."""
    return objet.get("id") or objet.get("properties", {}).get("id")


def _liaison_cliquee(objets: dict) -> str | None:
    """Identifiant de la liaison cliquée sur la carte, ou None."""
    cliques = objets.get("liaisons")
    return _identifiant(cliques[0]) if cliques else None


def _afficher_voies_communes(identifiant: str, communes: list[tuple[str, float]], df_service: pd.DataFrame,
                             groupes: pd.DataFrame, mode: str, mois: pd.Timestamp) -> None:
    """État de toutes les liaisons qui passent par les mêmes voies que la liaison cliquée.

    Classement en barres (même graphique que la page Synthèse), la liaison cliquée comprise,
    puis le détail chiffré dans un tableau dépliable.
    """
    if not communes:
        encadre_info("Aucune autre liaison affichée ne passe par les mêmes voies ce mois-ci.")
        return
    km = dict(communes)
    reperee = f"{identifiant} (liaison cliquée)"
    lignes = avec_paire(df_service[df_service["date"] == mois])
    lignes = lignes.assign(liaison=lignes["gare_a"] + " ↔ " + lignes["gare_b"])
    lignes = lignes[lignes["liaison"].isin({identifiant, *km})]
    lignes = lignes.assign(liaison=lignes["liaison"].replace({identifiant: reperee}))
    afficher_classement(
        lignes, "liaison",
        titre=f"Les {len(communes)} liaisons qui passent par les mêmes voies, et la liaison cliquée, "
              f"de la moins à la plus régulière",
    )
    with st.expander("Voir les chiffres de ces liaisons (voies communes, évolution sur un an…)"):
        table = _tableau(groupes[groupes["liaison"].isin(km)], "liaison", "Liaison (deux sens)", mode)
        table.insert(1, "Voies communes (km)", table["Liaison (deux sens)"].map(km).round(0).astype(int))
        st.dataframe(table, hide_index=True, width="stretch")


def _afficher_detail(objets: dict, df_service: pd.DataFrame, groupes: pd.DataFrame, gares: pd.DataFrame,
                     voies_communes: dict, service: str, mode: str, mois: pd.Timestamp) -> None:
    """Sous la carte : détail de la liaison, de la gare ou de la région cliquée."""
    identifiant = _liaison_cliquee(objets)
    gare = (objets.get("gares") or [None])[0]
    region = (objets.get("regions") or [None])[0]
    if not (identifiant or gare or region):
        return

    st.markdown('<div class="rf-espace"></div>', unsafe_allow_html=True)
    if region:
        nom = _identifiant(region)
        titre_detail(f"TER · {nom}")
        afficher_tuiles(df_service[df_service["region"] == nom], mois, f"Région {nom}")
        return

    if identifiant:
        gare_a, gare_b = identifiant.split(" ↔ ")
        lignes = avec_paire(df_service)
        lignes = lignes[(lignes["gare_a"] == gare_a) & (lignes["gare_b"] == gare_b)]
        titre_detail(f"{service} · {identifiant}")
        afficher_tuiles(lignes, mois, f"{lignes['perimetre'].nunique()} sens de circulation")
        _afficher_voies_communes(identifiant, voies_communes.get(identifiant, []), df_service, groupes, mode, mois)
        return

    # Gare : toutes les liaisons affichées qui la desservent ce mois-ci
    nom = _identifiant(gare)
    noms_donnees = set(gares.index[gares["nom_officiel"] == nom])
    dessert = [bool(noms_donnees & set(composantes(a) + composantes(b)))
               for a, b in zip(groupes["gare_a"], groupes["gare_b"])]
    liaisons_gare = groupes[dessert]
    titre_detail(f"{service} · gare {nom}")
    lignes = avec_paire(df_service)
    cles = set(zip(liaisons_gare["gare_a"], liaisons_gare["gare_b"]))
    lignes = lignes[[paire in cles for paire in zip(lignes["gare_a"], lignes["gare_b"])]]
    afficher_tuiles(lignes, mois, f"{len(liaisons_gare)} liaison(s) desservant la gare")
    with st.container(key="carte-liaisons-gare"):
        st.markdown(f'<div class="rf-graph-titre">Liaisons de la gare {nom}, de la moins bonne à la meilleure</div>',
                    unsafe_allow_html=True)
        st.dataframe(_tableau(liaisons_gare, "liaison", "Liaison (deux sens)", mode), hide_index=True, width="stretch")


def titre_detail(texte: str) -> None:
    """Petit titre violet au-dessus du détail (même style que les titres de graphiques)."""
    st.markdown(f'<div class="rf-graph-titre" style="font-size:1rem">Détail · {texte}</div>',
                unsafe_allow_html=True)
