#!/usr/bin/env python3
"""
preparer_carte.py — ÉTAPE 2 bis du pipeline : données de la page « Carte »

Lit les référentiels géographiques collectés à l'étape 1 (data/raw/) et la
table de base de l'étape 2 (data/processed/regularite_mensuelle.csv), puis
écrit dans data/processed/ :

1. carte_liaisons.json
   Une entrée par relation Intercités ou TGV. Les deux sens sont regroupés :
   PARIS → LYON et LYON → PARIS forment une seule ligne sur la carte.
     type_train      "TGV" ou "Intercités"
     gare_a, gare_b  les deux gares, écrites comme dans les données
     traces          liste de tracés, chacun une liste de [longitude, latitude]
                     (plusieurs tracés si une gare est double, ex. « ALBI/RODEZ »)
     troncons        pour chaque tracé, la suite des tronçons de voie empruntés
                     (identifiants de carte_troncons.json)
     longueur_km     longueur du tracé
     trace_reel      True : le tracé suit les voies ; False : ligne droite de
                     secours (gare introuvable ou itinéraire impossible)

2. carte_troncons.json
   Géométrie de chaque tronçon de voie emprunté par au moins une liaison.
   Deux liaisons qui passent sur les mêmes voies (ex. LGV Paris–Lyon) ont des
   tronçons en commun : le dashboard s'en sert pour montrer, au clic sur une
   liaison, l'état de toutes celles qui passent par ses voies.

3. carte_gares.csv
   Une ligne par gare citée dans les données : nom dans les données,
   nom officiel SNCF, latitude, longitude.

4. carte_regions.json
   Contours des régions de France métropolitaine (carte du TER).

Comment le tracé est reconstitué
--------------------------------
Les données de régularité donnent seulement la gare de départ et la gare
d'arrivée. Pour dessiner un tracé réaliste plutôt qu'une ligne droite, on
cherche l'itinéraire le plus rapide sur le vrai réseau ferré :
  - réseau = tronçons de SNCF Réseau avec leur tracé et leur vitesse maximale,
    sans les lignes fermées ou neutralisées ;
  - TGV : chemin le plus RAPIDE (temps = longueur / vitesse maximale), donc
    les lignes à grande vitesse (LGV) sont naturellement choisies ;
  - Intercités : chemin le plus COURT sur les lignes classiques (LGV interdites,
    ils n'y roulent pas ; voies très lentes pénalisées, souvent du fret) :
    les Intercités suivent les grandes lignes directes, même lentes ;
  - recherche du chemin : algorithme de Dijkstra.
C'est une RECONSTITUTION : un train réel peut prendre un autre itinéraire
(desserte, travaux...). Chaque tracé est contrôlé : s'il est beaucoup plus
long que la ligne droite, un avertissement est écrit dans les logs.

Les fichiers bruts sont seulement LUS, jamais modifiés.

Usage : python src/preparer_carte.py   (normalement appelé par run.sh)
"""

import heapq
import json
import math
import os
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path

# =============================================================================
# CONFIGURATION
# =============================================================================

# --- Localisation du projet (aucun chemin en dur, comme preprocess.py) --------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / os.environ.get("RAW_DIR", "data/raw")
PROCESSED_DIR_REL = os.environ.get("PROCESSED_DIR", "data/processed")
PROCESSED_DIR = PROJECT_ROOT / PROCESSED_DIR_REL
LOG_DIR_REL = os.environ.get("LOG_DIR", "logs")

LOG_FILE = Path(
    os.environ.get("LOG_FILE")
    or PROJECT_ROOT / LOG_DIR_REL / f"carte_{datetime.now():%Y%m%d_%H%M%S}.log"
)
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
LOG_TAG = "carte"

# --- Fichiers bruts (noms = identifiants de CARTE_DATASETS et REGIONS_DATASET, config.env) ---
FICHIERS_BRUTS = {
    "vitesses": "vitesse-maximale-nominale-sur-ligne.json",   # tracé + vitesse max des tronçons
    "statuts": "lignes-par-statut.json",                      # tronçons exploités, fermés...
    "lgv": "lignes-lgv-et-par-ecartement.json",               # lignes à grande vitesse
    "gares": "gares-de-voyageurs.json",                       # position des gares
    "regions": "georef-france-region.json",                   # contours des régions
    "voies": "fichier-de-formes-des-voies-du-reseau-ferre-national.json",  # lignes manquantes (facultatif)
}
FICHIER_REGULARITE = "regularite_mensuelle.csv"

# --- Paramètres du calcul des tracés -----------------------------------------
RACCORD_MAX_M = 60        # extrémité de tronçon à moins de 60 m d'une autre voie : raccordée
RACCORD_GARE_MAX_M = 500  # 2e passage : extrémité encore isolée, jusqu'à 500 m (ex. deux lignes
                          # qui se terminent dans la même gare, sans se toucher dans les données)
RAYON_GARE_M = 1500       # une gare se branche sur les voies situées à moins de 1,5 km
VITESSE_ACCES_KMH = 30    # vitesse fictive du court trajet gare → voie (favorise la voie la plus proche)
VITESSE_DEFAUT_KMH = 80   # vitesse d'un tronçon dont la vitesse maximale est illisible
VITESSE_LENTE_KMH = 60    # Intercités : une voie limitée sous 60 km/h compte double
PENALITE_VOIE_LENTE = 2   #   (voies de fret, de gare...) pour ne pas servir de raccourci
DETOUR_MAX = 2.0          # tracé plus de 2 fois plus long que la ligne droite : avertissement
SIMPLIFICATION_M = 200    # précision du tracé final : allège la carte, écart invisible
                          # jusqu'au zoom maximal du dashboard (1 pixel ≈ 200 m)

# --- Gares : nom dans les données de régularité → nom officiel ---------------
# La plupart des gares se retrouvent automatiquement (majuscules, accents et
# tirets ignorés, « ST » = « SAINT »). Cette table règle les cas restants.
# Clé = nom normalisé (voir normaliser) ; valeur = nom dans gares-de-voyageurs.
CORRESPONDANCE_GARES = {
    "BELLEGARDE AIN": "Bellegarde-sur-Valserine",
    "BOULOGNE VILLE": "Boulogne-sur-Mer",
    "DIJON VILLE": "Dijon",
    "LA ROCHELLE VILLE": "La Rochelle",
    "LE CREUSOT MONTCEAU MONTCHANIN": "Le Creusot - Montceau-les-Mines - Montchanin TGV",
    "LILLE": "Lille Europe",                    # « LILLE » regroupe Lille Europe et Lille Flandres
    "LYON": "Lyon Part Dieu",
    "MONTPELLIER": "Montpellier Saint-Roch",
    "MULHOUSE VILLE": "Mulhouse",
    "NICE VILLE": "Nice",
    "PARIS LYON": "Paris Gare de Lyon",
    "PARIS NORD": "Paris Gare du Nord",
    "PARIS VAUGIRARD": "Paris Montparnasse",    # Vaugirard = quais annexes de Montparnasse
    "VALENCE ALIXAN TGV": "Valence TGV Rhône-Alpes Sud",
}

TYPES_LIAISONS = ["TGV", "Intercités"]   # le TER est publié par région : pas de tracé

# --- Lignes absentes du fichier des vitesses, reprises du fichier des voies ---
# code_ligne : (vitesse maximale en km/h, LGV ou non)
LIGNES_COMPLEMENTAIRES = {
    "226310": (270, True),   # LGV d'interconnexion Est : Roissy, Marne-la-Vallée (TGV province-province)
}


# =============================================================================
# LOGS (même format que scripts/utils.sh et preprocess.py)
# =============================================================================

def _log(niveau: str, message: str) -> None:
    """Écrit une ligne horodatée dans le terminal ET dans le fichier de log."""
    ligne = f"{datetime.now():%Y-%m-%d %H:%M:%S} [{niveau}] [{LOG_TAG}] {message}"
    print(ligne, file=sys.stderr)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(ligne + "\n")


def log_info(message: str) -> None:
    _log("INFO ", message)


def log_warn(message: str) -> None:
    _log("WARN ", message)


def log_error(message: str) -> None:
    _log("ERROR", message)


def log_step(message: str) -> None:
    _log("STEP ", f"========== {message} ==========")


try:
    import numpy as np
    import pandas as pd
except ImportError:
    log_error("numpy ou pandas introuvable. Activez le venv puis : pip install -r requirements.txt")
    sys.exit(1)


class ErreurCarte(Exception):
    """Erreur attendue (fichier absent, contrôle en échec...) : arrêt propre."""


# =============================================================================
# 1. CHARGEMENT
# =============================================================================

def charger_brut(cle: str, obligatoire: bool = True) -> list[dict]:
    """Lit un fichier brut JSON (liste d'enregistrements) de data/raw/.

    Fichier absent : erreur s'il est obligatoire, sinon avertissement et liste vide.
    """
    chemin = RAW_DIR / FICHIERS_BRUTS[cle]
    if not chemin.is_file():
        if not obligatoire:
            log_warn(f"Fichier facultatif absent : {chemin.name} (les tracés seront moins complets)")
            return []
        raise ErreurCarte(f"fichier brut introuvable : {chemin.name} (relancez la collecte : bash run.sh)")
    with open(chemin, encoding="utf-8") as f:
        donnees = json.load(f)
    log_info(f"Lecture de {chemin.name} : {len(donnees)} enregistrements")
    return donnees


# =============================================================================
# 2. OUTILS GÉOGRAPHIQUES
# =============================================================================

def distance_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Distance en mètres entre deux points proches (approximation plane, précise à < 1 %)."""
    dx = (lon2 - lon1) * 111_320 * math.cos(math.radians((lat1 + lat2) / 2))
    dy = (lat2 - lat1) * 110_574
    return math.hypot(dx, dy)


def distance_vol_oiseau_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Distance à vol d'oiseau (formule de haversine), en km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def simplifier(points: list[tuple[float, float]], tolerance_m: float) -> list[tuple[float, float]]:
    """Algorithme de Douglas-Peucker : retire les points inutiles d'un tracé.

    Un point est gardé s'il s'écarte de plus de tolerance_m de la droite qui
    relie ses voisins gardés. Le premier et le dernier point sont toujours gardés.
    """
    if len(points) <= 2:
        return points
    tableau = np.asarray(points)
    cos_lat = math.cos(math.radians(float(tableau[:, 1].mean())))
    x, y = tableau[:, 0] * 111_320 * cos_lat, tableau[:, 1] * 110_574
    garder = np.zeros(len(points), dtype=bool)
    garder[[0, -1]] = True
    a_traiter = [(0, len(points) - 1)]
    while a_traiter:
        i, j = a_traiter.pop()
        if j <= i + 1:
            continue
        dx, dy = x[j] - x[i], y[j] - y[i]
        longueur = math.hypot(dx, dy)
        px, py = x[i + 1:j] - x[i], y[i + 1:j] - y[i]
        if longueur == 0:
            ecarts = np.hypot(px, py)
        else:
            ecarts = np.abs(px * dy - py * dx) / longueur
        k = int(np.argmax(ecarts))
        if ecarts[k] > tolerance_m:
            k += i + 1
            garder[k] = True
            a_traiter += [(i, k), (k, j)]
    return [points[k] for k in np.flatnonzero(garder)]


def pk_km(texte) -> float | None:
    """Point kilométrique SNCF → km. Ex. « 003+771 » → 3.771 ; « 000-377 » → -0.377."""
    correspondance = re.fullmatch(r"\s*(-?\d+)([+-])(\d+)\s*", str(texte or ""))
    if not correspondance:
        return None
    km, signe, metres = correspondance.groups()
    return int(km) + (int(metres) if signe == "+" else -int(metres)) / 1000


# =============================================================================
# 3. RÉSEAU FERRÉ (tronçons exploités, avec vitesse et type LGV)
# =============================================================================

def intervalles_par_ligne(enregistrements: list[dict], garder) -> dict[str, list[tuple[float, float]]]:
    """Pour chaque ligne (code_ligne), intervalles de PK des enregistrements qui vérifient garder()."""
    intervalles = defaultdict(list)
    for e in enregistrements:
        debut, fin = pk_km(e.get("pkd")), pk_km(e.get("pkf"))
        if garder(e) and debut is not None and fin is not None:
            intervalles[e["code_ligne"]].append((min(debut, fin), max(debut, fin)))
    return intervalles


def part_couverte(intervalles: list[tuple[float, float]], debut: float, fin: float) -> float:
    """Part de [debut, fin] couverte par les intervalles (entre 0 et 1)."""
    bas, haut = min(debut, fin), max(debut, fin)
    if haut - bas < 1e-6:   # tronçon réduit à un point
        return float(any(a <= bas <= b for a, b in intervalles))
    couvert = sum(max(0.0, min(haut, b) - max(bas, a)) for a, b in intervalles)
    return min(1.0, couvert / (haut - bas))


def preparer_troncons(vitesses: list[dict], statuts: list[dict], lgv: list[dict], voies: list[dict]) -> list[dict]:
    """Tronçons utilisables pour les tracés : géométrie, vitesse (km/h), LGV ou non.

    Un tronçon est gardé s'il est en majorité sur une portion « Exploitée » de
    sa ligne (lignes-par-statut). Une ligne absente de ce fichier est gardée.
    Les LIGNES_COMPLEMENTAIRES absentes du fichier des vitesses sont ajoutées
    à partir du fichier des voies.
    """
    lignes_connues = {e["code_ligne"] for e in statuts}
    exploitees = intervalles_par_ligne(statuts, lambda e: str(e.get("statut", "")).startswith("Exploit"))
    grande_vitesse = intervalles_par_ligne(lgv, lambda e: "grande vitesse" in str(e.get("catlig", "")).lower())

    troncons, retires, sans_geometrie = [], 0, 0
    for e in vitesses:
        geometrie = (e.get("geo_shape") or {}).get("geometry") or {}
        if geometrie.get("type") != "LineString" or len(geometrie.get("coordinates", [])) < 2:
            sans_geometrie += 1
            continue
        code, debut, fin = e["code_ligne"], pk_km(e.get("pkd")), pk_km(e.get("pkf"))
        if code in lignes_connues:
            if debut is None or fin is None:
                exploite = code in exploitees
            else:
                exploite = part_couverte(exploitees.get(code, []), debut, fin) >= 0.5
            if not exploite:
                retires += 1
                continue
        est_lgv = debut is not None and fin is not None and part_couverte(grande_vitesse.get(code, []), debut, fin) >= 0.5
        try:
            vitesse = float(e.get("v_max"))
        except (TypeError, ValueError):
            vitesse = VITESSE_DEFAUT_KMH
        troncons.append({
            "points": [(float(x), float(y)) for x, y in geometrie["coordinates"]],
            "vitesse": vitesse if vitesse > 0 else VITESSE_DEFAUT_KMH,
            "lgv": est_lgv,
        })

    # Lignes manquantes : une seule voie (la plus longue), sinon les deux voies
    # parallèles se raccorderaient l'une à l'autre au lieu de rejoindre le réseau
    lignes_presentes = {e["code_ligne"] for e in vitesses}
    for code, (vitesse, est_lgv) in LIGNES_COMPLEMENTAIRES.items():
        if code in lignes_presentes:
            continue
        candidates = [((e.get("geo_shape") or {}).get("geometry") or {}) for e in voies if e.get("code_ligne") == code]
        candidates = [g["coordinates"] for g in candidates if g.get("type") == "LineString"]
        if not candidates:
            log_warn(f"Ligne {code} introuvable dans le fichier des voies : tracés possibles moins réalistes")
            continue
        points = max(candidates, key=len)
        troncons.append({"points": [(float(x), float(y)) for x, y in points], "vitesse": vitesse, "lgv": est_lgv})
        log_info(f"Ligne {code} ajoutée depuis le fichier des voies ({len(points)} points)")
    log_info(
        f"Réseau : {len(troncons)} tronçons exploités gardés, {retires} retirés (lignes fermées, "
        f"neutralisées...), {sans_geometrie} sans tracé ; dont {sum(t['lgv'] for t in troncons)} tronçons de LGV"
    )
    return troncons


class Reseau:
    """Graphe du réseau ferré : un nœud = un point de voie, une arête = un bout de voie.

    Chaque arête porte sa longueur (m), son temps de parcours (s) et l'indication LGV.
    """

    def __init__(self, troncons: list[dict]):
        self.lon, self.lat = [], []
        self.troncon_du_noeud = []   # premier tronçon de chaque nœud (pour les raccords)
        self.voisins = []            # pour chaque nœud : {voisin: (longueur_m, temps_s, lgv)}
        self._index = {}
        extremites = []
        for numero, troncon in enumerate(troncons):
            noeuds = [self._noeud(x, y, numero) for x, y in troncon["points"]]
            vitesse_ms = troncon["vitesse"] / 3.6
            for a, b in zip(noeuds, noeuds[1:]):
                longueur = distance_m(self.lon[a], self.lat[a], self.lon[b], self.lat[b])
                self._relier(a, b, longueur, longueur / vitesse_ms, troncon["lgv"])
            extremites += [(numero, noeuds[0], troncon), (numero, noeuds[-1], troncon)]
        self._raccorder(extremites, troncons)
        # Copies numpy des coordonnées : recherche rapide des voies proches d'une gare
        self._lon_np, self._lat_np = np.asarray(self.lon), np.asarray(self.lat)
        self._troncon_np = np.asarray(self.troncon_du_noeud)

    def _noeud(self, x: float, y: float, troncon: int) -> int:
        cle = (round(x, 6), round(y, 6))   # 6 décimales ≈ 10 cm : même point = même nœud
        noeud = self._index.get(cle)
        if noeud is None:
            noeud = len(self.lon)
            self._index[cle] = noeud
            self.lon.append(cle[0])
            self.lat.append(cle[1])
            self.troncon_du_noeud.append(troncon)
            self.voisins.append({})
        return noeud

    def _relier(self, a: int, b: int, longueur: float, temps: float, lgv: bool) -> None:
        if a == b:
            return
        existant = self.voisins[a].get(b)
        if existant is None or temps < existant[1]:   # deux tronçons superposés : le plus rapide
            self.voisins[a][b] = self.voisins[b][a] = (longueur, temps, lgv)

    def _raccorder(self, extremites: list, troncons: list[dict]) -> None:
        """Raccorde les extrémités de tronçons « dans le vide » au point de voie le plus proche.

        Dans les fichiers de SNCF Réseau, deux tronçons qui se suivent ne partagent
        pas toujours exactement le même point : il reste souvent quelques mètres
        (1er passage, RACCORD_MAX_M). Deux lignes qui se rejoignent dans une gare
        peuvent même s'arrêter à quelques centaines de mètres l'une de l'autre
        (2e passage, RACCORD_GARE_MAX_M, pour les extrémités encore isolées).
        """
        for distance_max in (RACCORD_MAX_M, RACCORD_GARE_MAX_M):
            # Grille : cases d'au moins distance_max de côté → il suffit de regarder les 9 cases voisines
            taille = distance_max / 70_000   # en degrés (1° de longitude ≈ 70 à 85 km en France)
            grille = defaultdict(list)
            for noeud, (x, y) in enumerate(zip(self.lon, self.lat)):
                grille[(math.floor(x / taille), math.floor(y / taille))].append(noeud)

            raccords = 0
            for numero, noeud, troncon in extremites:
                if len(self.voisins[noeud]) > 1:   # déjà relié à un autre tronçon
                    continue
                x, y = self.lon[noeud], self.lat[noeud]
                cx, cy = math.floor(x / taille), math.floor(y / taille)
                meilleur, distance_min = None, distance_max
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        for autre in grille.get((cx + dx, cy + dy), ()):
                            if self.troncon_du_noeud[autre] == numero:
                                continue
                            d = distance_m(x, y, self.lon[autre], self.lat[autre])
                            if d < distance_min:
                                meilleur, distance_min = autre, d
                if meilleur is not None:
                    autre_lgv = troncons[self.troncon_du_noeud[meilleur]]["lgv"]
                    self._relier(noeud, meilleur, distance_min, distance_min / (troncon["vitesse"] / 3.6),
                                 troncon["lgv"] and autre_lgv)
                    raccords += 1
            log_info(f"Réseau : {raccords} raccords de moins de {distance_max} m ajoutés")
        log_info(f"Réseau : {len(self.lon)} points de voie au total")

    def points_proches(self, lon: float, lat: float, rayon_m: float, maximum: int = 8) -> list[tuple[int, float]]:
        """Points de voie à moins de rayon_m : le plus proche de chaque tronçon, du plus près au plus loin."""
        dx =(self._lon_np - lon) * 111_320 * math.cos(math.radians(lat))
        dy = (self._lat_np - lat) * 110_574
        distances = np.hypot(dx, dy)
        proches = np.flatnonzero(distances < rayon_m)
        proches = proches[np.argsort(distances[proches])]
        resultat, troncons_vus = [], set()
        for noeud in proches:
            troncon = self._troncon_np[noeud]
            if troncon not in troncons_vus:
                troncons_vus.add(troncon)
                resultat.append((int(noeud), float(distances[noeud])))
                if len(resultat) == maximum:
                    break
        return resultat


def cout_intercites(longueur: float, temps: float) -> float:
    """Coût d'un bout de voie pour les Intercités : sa longueur, doublée si la voie est très lente."""
    vitesse_kmh = longueur / temps * 3.6 if temps > 0 else math.inf
    return longueur * (PENALITE_VOIE_LENTE if vitesse_kmh < VITESSE_LENTE_KMH else 1)


class GrapheReduit:
    """Réseau simplifié pour le calcul d'itinéraire.

    Les suites de points sans bifurcation sont fusionnées en une seule « chaîne »
    (environ 20 fois moins d'éléments) : la recherche d'itinéraire est bien plus rapide.
    Les gares sont ajoutées comme des nœuds reliés aux voies proches.
    """

    def __init__(self, reseau: Reseau, gares: dict[str, tuple[float, float]]):
        self.chaines = []                       # {points, longueur, temps, cout_ic, lgv}
        self.adjacence = defaultdict(list)      # nœud → [(voisin, numéro de chaîne, sens)]
        self.noeud_gare = {}

        acces = {nom: reseau.points_proches(lon, lat, RAYON_GARE_M) for nom, (lon, lat) in gares.items()}
        importants = {n for n, voisins in enumerate(reseau.voisins) if len(voisins) != 2}
        importants |= {noeud for points in acces.values() for noeud, _ in points}
        for n, voisins in enumerate(reseau.voisins):   # changement LGV / ligne classique
            if len(voisins) == 2 and len({lgv for _, _, lgv in voisins.values()}) == 2:
                importants.add(n)

        # Chaînes : on part de chaque nœud important et on suit la voie jusqu'au suivant
        deja_vu = set()
        for depart in importants:
            for suivant in reseau.voisins[depart]:
                arete = (min(depart, suivant), max(depart, suivant))
                if arete in deja_vu:
                    continue
                deja_vu.add(arete)
                longueur, temps, lgv = reseau.voisins[depart][suivant]
                cout_ic = cout_intercites(longueur, temps)
                noeuds, precedent, courant = [depart, suivant], depart, suivant
                while courant not in importants:
                    (apres, (l, t, _)), = [(v, a) for v, a in reseau.voisins[courant].items() if v != precedent]
                    deja_vu.add((min(courant, apres), max(courant, apres)))
                    longueur, temps, cout_ic = longueur + l, temps + t, cout_ic + cout_intercites(l, t)
                    noeuds.append(apres)
                    precedent, courant = courant, apres
                points = [(reseau.lon[n], reseau.lat[n]) for n in noeuds]
                self._ajouter_chaine(depart, courant, points, longueur, temps, cout_ic, lgv)

        # Gares : nœuds supplémentaires, reliés par un court trajet fictif aux voies proches
        prochain = len(reseau.lon)
        for nom, (lon, lat) in gares.items():
            if not acces[nom]:
                continue
            self.noeud_gare[nom] = prochain
            for noeud, distance in acces[nom]:
                points = [(lon, lat), (reseau.lon[noeud], reseau.lat[noeud])]
                self._ajouter_chaine(prochain, noeud, points, distance, distance / (VITESSE_ACCES_KMH / 3.6),
                                     distance * PENALITE_VOIE_LENTE, False)
            prochain += 1
        log_info(f"Graphe réduit : {len(self.chaines)} chaînes ; {len(self.noeud_gare)} gares reliées au réseau")

    def _ajouter_chaine(self, a: int, b: int, points: list, longueur: float, temps: float,
                        cout_ic: float, lgv: bool) -> None:
        numero = len(self.chaines)
        self.chaines.append({"points": points, "longueur": longueur, "temps": temps, "cout_ic": cout_ic, "lgv": lgv})
        self.adjacence[a].append((b, numero, 1))
        self.adjacence[b].append((a, numero, -1))

    def itineraires(self, source: str, cibles: list[str], type_train: str) -> dict[str, list[tuple[int, int]]]:
        """Algorithme de Dijkstra : meilleur chemin de la gare source vers chaque cible.

        TGV : chemin le plus rapide. Intercités : chemin le plus court, sans LGV.
        Renvoie, pour chaque cible atteinte, la suite des (numéro de chaîne, sens).
        """
        cout = "temps" if type_train == "TGV" else "cout_ic"
        interdire_lgv = type_train == "Intercités"
        depart = self.noeud_gare[source]
        restantes = {self.noeud_gare[c]: c for c in cibles if c in self.noeud_gare}
        temps_min, precedent = {depart: 0.0}, {}
        file = [(0.0, depart)]
        while file and restantes:
            temps, noeud = heapq.heappop(file)
            if temps > temps_min[noeud]:
                continue
            restantes.pop(noeud, None)
            for voisin, numero, sens in self.adjacence[noeud]:
                chaine = self.chaines[numero]
                if interdire_lgv and chaine["lgv"]:
                    continue
                nouveau = temps + chaine[cout]
                if nouveau < temps_min.get(voisin, math.inf):
                    temps_min[voisin] = nouveau
                    precedent[voisin] = (noeud, numero, sens)
                    heapq.heappush(file, (nouveau, voisin))

        # On remonte de chaque cible jusqu'à la source grâce à « precedent »
        resultat = {}
        for cible in cibles:
            noeud = self.noeud_gare.get(cible)
            if noeud is None or noeud not in temps_min:
                continue
            etapes = []
            while noeud != depart:
                noeud_avant, numero, sens = precedent[noeud]
                etapes.append((numero, sens))
                noeud = noeud_avant
            resultat[cible] = etapes[::-1]
        return resultat

    def trace(self, etapes: list[tuple[int, int]]) -> tuple[list[tuple[float, float]], float]:
        """Assemble les chaînes d'un itinéraire : (points du tracé simplifié, longueur en km)."""
        points, longueur = [], 0.0
        for numero, sens in etapes:
            chaine = self.chaines[numero]
            if "simplifie" not in chaine:   # chaque chaîne n'est simplifiée qu'une fois
                chaine["simplifie"] = simplifier(chaine["points"], SIMPLIFICATION_M)
            morceau = chaine["simplifie"] if sens == 1 else chaine["simplifie"][::-1]
            points += morceau if not points else morceau[1:]
            longueur += chaine["longueur"]
        return points, longueur / 1000


# =============================================================================
# 4. GARES : nom dans les données → position
# =============================================================================

def normaliser(nom: str) -> str:
    """Majuscules sans accents ni ponctuation, « ST » → « SAINT ». Ex. « Nîmes » → « NIMES »."""
    nom = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().upper()
    nom = re.sub(r"[-'’/().]", " ", nom)
    nom = re.sub(r"\bSTE\b", "SAINTE", re.sub(r"\bST\b", "SAINT", nom))
    return " ".join(nom.split())


def composantes(gare: str) -> list[str]:
    """Une gare « double » des données (ex. « ALBI/RODEZ ») → ses gares (« ALBI », « RODEZ »)."""
    return [partie.strip() for partie in gare.split("/") if partie.strip()]


def trouver_gares(noms: set[str], gares_brutes: list[dict]) -> pd.DataFrame:
    """Associe chaque gare des données à une gare officielle (nom et position).

    Ordre de recherche : table CORRESPONDANCE_GARES, puis nom identique, puis
    nom officiel qui commence par le nom cherché (ex. « BRIVE » → « Brive-la-Gaillarde »),
    en préférant les grandes gares (segment A, puis B, puis C).
    """
    officielles = []
    for g in gares_brutes:
        position = g.get("position_geographique") or {}
        if g.get("nom") and position.get("lon") is not None:
            segment = str(g.get("segment_drg") or "C")[0]
            officielles.append((normaliser(g["nom"]), g["nom"], segment, position["lon"], position["lat"]))
    par_nom_officiel = {nom: (nom, lon, lat) for _, nom, _, lon, lat in officielles}

    lignes, introuvables = [], []
    for nom in sorted(noms):
        cle = normaliser(nom)
        if cle in CORRESPONDANCE_GARES and CORRESPONDANCE_GARES[cle] in par_nom_officiel:
            trouvee = par_nom_officiel[CORRESPONDANCE_GARES[cle]]
        else:
            candidates = [g for g in officielles if g[0] == cle] or \
                         [g for g in officielles if g[0].startswith(cle + " ")]
            candidates.sort(key=lambda g: (g[2], len(g[0])))
            trouvee = candidates[0][1:2] + candidates[0][3:] if candidates else None
        if trouvee is None:
            introuvables.append(nom)
            continue
        lignes.append({"gare": nom, "nom_officiel": trouvee[0], "longitude": trouvee[1], "latitude": trouvee[2]})

    if introuvables:
        log_warn(f"Gares sans position (leurs liaisons seront absentes de la carte) : {', '.join(introuvables)}")
    log_info(f"Gares : {len(lignes)} positionnées sur {len(noms)}")
    return pd.DataFrame(lignes, columns=["gare", "nom_officiel", "latitude", "longitude"])


# =============================================================================
# 5. TRACÉS DES LIAISONS
# =============================================================================

def lire_relations() -> pd.DataFrame:
    """Relations Intercités et TGV de la table de base (deux sens regroupés)."""
    chemin = PROCESSED_DIR / FICHIER_REGULARITE
    if not chemin.is_file():
        raise ErreurCarte(f"{FICHIER_REGULARITE} introuvable : lancez d'abord l'étape 2 (src/preprocess.py)")
    liaisons = pd.read_csv(chemin, usecols=["type_train", "gare_depart", "gare_arrivee"])
    liaisons = liaisons[liaisons["type_train"].isin(TYPES_LIAISONS)].dropna().drop_duplicates()
    paires = liaisons[["gare_depart", "gare_arrivee"]].apply(sorted, axis=1, result_type="expand")
    relations = pd.DataFrame({"type_train": liaisons["type_train"], "gare_a": paires[0], "gare_b": paires[1]})
    return relations.drop_duplicates().sort_values(["type_train", "gare_a", "gare_b"], ignore_index=True)


def arrondir(points: list) -> list[list[float]]:
    """Coordonnées arrondies à 5 décimales (≈ 1 m) : fichiers plus légers."""
    return [[round(x, 5), round(y, 5)] for x, y in points]


def calculer_traces(relations: pd.DataFrame, gares: pd.DataFrame,
                    graphe: GrapheReduit) -> tuple[list[dict], dict[str, list]]:
    """Tracé de chaque relation : itinéraire sur le réseau, ou ligne droite de secours.

    Renvoie (liaisons, tronçons) :
      - pour chaque liaison, la suite des tronçons de voie empruntés (identifiants) ;
      - la géométrie de chaque tronçon utilisé. Deux liaisons qui passent sur les
        mêmes voies ont les mêmes identifiants : le dashboard sait ainsi quelles
        liaisons se partagent une LGV, et sur combien de kilomètres.
    """
    position = {g.gare: (g.longitude, g.latitude) for g in gares.itertuples()}
    nom_officiel = {g.gare: g.nom_officiel for g in gares.itertuples()}
    resultats, geometries = [], {}
    for type_train, groupe in relations.groupby("type_train", sort=False):
        # Paires de gares à relier (une gare double donne plusieurs paires)
        paires = set()
        for r in groupe.itertuples():
            for a in composantes(r.gare_a):
                for b in composantes(r.gare_b):
                    if a != b and a in position and b in position:
                        paires.add(tuple(sorted((a, b))))

        # Une recherche par gare de départ : on part des gares qui ont le plus de paires
        itineraires, restantes = {}, set(paires)
        while restantes:
            compte = defaultdict(int)
            for a, b in restantes:
                compte[a] += 1
                compte[b] += 1
            source = max(compte, key=compte.get)
            cibles = [b if a == source else a for a, b in restantes if source in (a, b)]
            trouves = graphe.itineraires(nom_officiel[source], [nom_officiel[c] for c in cibles], type_train) \
                if nom_officiel[source] in graphe.noeud_gare else {}
            for cible in cibles:
                paire = tuple(sorted((source, cible)))
                etapes = trouves.get(nom_officiel[cible])
                if etapes is None:
                    itineraires[paire] = None
                else:
                    points, longueur = graphe.trace(etapes)
                    numeros = [numero for numero, _ in etapes]
                    if source != paire[0]:   # tracé toujours de a vers b
                        points, numeros = points[::-1], numeros[::-1]
                    itineraires[paire] = (points, longueur, numeros)
                restantes.discard(paire)

        # Assemblage par relation, avec contrôle du détour
        reels, droites, detours = 0, [], []
        for r in groupe.itertuples():
            traces, troncons, longueur, reel = [], [], 0.0, True
            for a in composantes(r.gare_a):
                for b in composantes(r.gare_b):
                    if a == b or a not in position or b not in position:
                        continue
                    paire = tuple(sorted((a, b)))
                    resultat = itineraires.get(paire)
                    vol = distance_vol_oiseau_km(*position[a], *position[b])
                    if resultat is None:   # secours : ligne droite, tronçon à part
                        points, km, reel = [position[paire[0]], position[paire[1]]], vol, False
                        identifiants = [f"droite:{paire[0]}|{paire[1]}"]
                        geometries[identifiants[0]] = arrondir(points)
                    else:
                        points, km, numeros = resultat
                        identifiants = [str(numero) for numero in numeros]
                        for numero in numeros:
                            geometries.setdefault(str(numero), arrondir(graphe.chaines[numero]["simplifie"]))
                        if vol > 0 and km / vol > DETOUR_MAX:
                            detours.append(f"{a} ↔ {b} ({km:.0f} km pour {vol:.0f} km à vol d'oiseau)")
                    traces.append(arrondir(points))
                    troncons.append(identifiants)
                    longueur = max(longueur, km)
            if not traces:
                continue
            reels += reel
            if not reel:
                droites.append(f"{r.gare_a} ↔ {r.gare_b}")
            resultats.append({
                "type_train": type_train, "gare_a": r.gare_a, "gare_b": r.gare_b,
                "traces": traces, "troncons": troncons, "longueur_km": round(longueur, 1), "trace_reel": reel,
            })

        log_info(f"{type_train} : {len(groupe)} relations, {reels} tracées sur le réseau, {len(droites)} en ligne droite")
        if droites:
            log_warn(f"{type_train} : itinéraire introuvable, ligne droite affichée : {', '.join(droites)}")
        if detours:
            log_warn(f"{type_train} : tracé(s) plus de {DETOUR_MAX:g} fois plus long(s) que la ligne droite : {', '.join(detours)}")
    log_info(f"Tronçons de voie empruntés par au moins une liaison : {len(geometries)}")
    return resultats, geometries


# =============================================================================
# 6. RÉGIONS (carte du TER)
# =============================================================================

def preparer_regions(regions_brutes: list[dict]) -> list[dict]:
    """Contours des régions : [{region, polygones: [[contour extérieur, trous...], ...]}]."""
    regions = []
    for r in regions_brutes:
        nom = r.get("reg_name")
        nom = nom[0] if isinstance(nom, list) else nom
        geometrie = (r.get("geo_shape") or {}).get("geometry") or {}
        if geometrie.get("type") == "Polygon":
            polygones = [geometrie["coordinates"]]
        elif geometrie.get("type") == "MultiPolygon":
            polygones = geometrie["coordinates"]
        else:
            log_warn(f"Région sans contour exploitable : {nom}")
            continue
        arrondis = [[[[round(x, 4), round(y, 4)] for x, y in anneau] for anneau in polygone] for polygone in polygones]
        regions.append({"region": nom, "polygones": arrondis})
    log_info(f"Régions : {len(regions)} contours")
    return sorted(regions, key=lambda r: r["region"])


# =============================================================================
# 7. CONTRÔLES ET ÉCRITURE
# =============================================================================

def verifier(liaisons: list[dict], troncons: dict, gares: pd.DataFrame, regions: list[dict]) -> None:
    """Contrôles avant écriture. Lève une erreur si un contrôle échoue."""
    erreurs = []
    if not liaisons:
        erreurs.append("aucune liaison tracée")
    inconnus = {t for l in liaisons for branche in l["troncons"] for t in branche} - set(troncons)
    if inconnus:
        erreurs.append(f"{len(inconnus)} tronçon(s) cité(s) par une liaison mais sans géométrie")
    if gares.empty:
        erreurs.append("aucune gare positionnée")
    hors_france = gares[~gares["longitude"].between(-5.5, 10) | ~gares["latitude"].between(41, 51.5)]
    if not hors_france.empty:
        erreurs.append(f"gare(s) hors de France : {', '.join(hors_france['gare'])}")
    regions_ter = set(pd.read_csv(PROCESSED_DIR / FICHIER_REGULARITE, usecols=["region"])["region"].dropna())
    sans_contour = regions_ter - {r["region"] for r in regions}
    if sans_contour:
        erreurs.append(f"région(s) TER sans contour : {', '.join(sorted(sans_contour))}")
    if erreurs:
        raise ErreurCarte("contrôles en échec : " + " ; ".join(erreurs))
    part_reelle = sum(l["trace_reel"] for l in liaisons) / len(liaisons)
    log_info(f"Contrôles OK : {part_reelle:.0%} des liaisons suivent les voies, toutes les régions TER ont un contour")


def ecrire(contenu, nom_fichier: str) -> None:
    """Écrit un fichier dans data/processed/ via un fichier temporaire (jamais de fichier à moitié écrit)."""
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    final = PROCESSED_DIR / nom_fichier
    temporaire = PROCESSED_DIR / f".{nom_fichier}.tmp"
    try:
        if isinstance(contenu, pd.DataFrame):
            contenu.to_csv(temporaire, index=False, encoding="utf-8")
        else:
            temporaire.write_text(json.dumps(contenu, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        temporaire.replace(final)
    finally:
        temporaire.unlink(missing_ok=True)
    taille = final.stat().st_size / 1e6
    log_info(f"  OK : {len(contenu)} éléments → {PROCESSED_DIR_REL}/{nom_fichier} ({taille:.1f} Mo)")


# =============================================================================
# PROGRAMME PRINCIPAL
# =============================================================================

def main() -> None:
    log_step("ÉTAPE 2 BIS : DONNÉES DE LA CARTE")
    debut = datetime.now()

    relations = lire_relations()
    noms_gares = {g for colonne in ("gare_a", "gare_b") for nom in relations[colonne] for g in composantes(nom)}
    gares = trouver_gares(noms_gares, charger_brut("gares"))

    troncons = preparer_troncons(charger_brut("vitesses"), charger_brut("statuts"), charger_brut("lgv"),
                                 charger_brut("voies", obligatoire=False))
    reseau = Reseau(troncons)
    positions_officielles = {g.nom_officiel: (g.longitude, g.latitude) for g in gares.itertuples()}
    graphe = GrapheReduit(reseau, positions_officielles)

    liaisons, geometries = calculer_traces(relations, gares, graphe)
    regions = preparer_regions(charger_brut("regions"))
    verifier(liaisons, geometries, gares, regions)

    ecrire(liaisons, "carte_liaisons.json")
    ecrire(geometries, "carte_troncons.json")
    ecrire(gares, "carte_gares.csv")
    ecrire(regions, "carte_regions.json")
    log_step(f"DONNÉES DE LA CARTE PRÊTES EN {(datetime.now() - debut).total_seconds():.0f} SECONDES")


if __name__ == "__main__":
    try:
        main()
    except ErreurCarte as erreur:
        log_error(f"Préparation de la carte interrompue : {erreur}")
        sys.exit(1)
    except Exception as erreur:
        log_error(f"Erreur inattendue : {type(erreur).__name__} : {erreur}")
        raise
