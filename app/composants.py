"""
composants.py — Blocs réutilisables du dashboard : style, en-tête, état des données,
filtres, indicateurs clés (KPI) et graphiques.

Les pages appellent ces fonctions : le code est écrit une seule fois et toutes les
pages gardent la même apparence.
"""

import html
import time
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from donnees import (
    CONFIG,
    DIMENSION,
    LIBELLE_DIMENSION,
    agreger,
    charger_regularite,
    disponibilite,
    donnees_type,
    etat_alimentation,
    indicateurs_mois,
    indicateurs_retards_mois,
    lisser_12_mois,
    mois_par_defaut,
    par_dimension,
    repartition_causes,
    repartition_durees,
    repartition_par_entite,
    total,
)

# =============================================================================
# COULEURS ET FEUILLE DE STYLE
# =============================================================================

# --- Palette SNCF (approchée à partir du dégradé du logo) ---------------------
SNCF_VIOLET = "#82276F"
SNCF_MAGENTA = "#A8197D"
SNCF_ROUGE = "#E2231A"

# --- Feuille de style : typographie et habillage SNCF -------------------------
# Montserrat (Google Fonts) pour les titres. Sans connexion internet, le
# navigateur utilise simplement la police par défaut : rien ne casse.
# Les accolades CSS sont doublées ({{ }}) car la chaîne est une f-string.
STYLE = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Montserrat:wght@500;600;700;800&display=block');

/* En-tête et bandeau de titre */
.rf-en-tete {{
  display: inline-block; font-family: 'Montserrat', sans-serif;
  font-size: 2.3rem; font-weight: 800; letter-spacing: -0.02em; line-height: 1.15;
  margin-bottom: 0.8rem;
  background: linear-gradient(90deg, {SNCF_VIOLET}, {SNCF_MAGENTA}, {SNCF_ROUGE});
  -webkit-background-clip: text; background-clip: text; color: transparent;
}}
.rf-bandeau {{
  background: linear-gradient(90deg, {SNCF_VIOLET}, {SNCF_MAGENTA}, {SNCF_ROUGE});
  color: white; padding: 1rem 1.3rem; border-radius: 0.7rem; margin-bottom: 1rem;
}}
.rf-titre {{ font-family: 'Montserrat', sans-serif; font-size: 1.9rem; font-weight: 700; line-height: 1.2; }}

/* Libellés des filtres : petites majuscules espacées, en violet, toujours sur une ligne */
.rf-label, [data-testid="stWidgetLabel"] p {{
  font-family: 'Montserrat', sans-serif; font-size: 0.78rem !important; font-weight: 600;
  text-transform: uppercase; letter-spacing: 0.06em; color: {SNCF_VIOLET}; margin-bottom: 0.25rem;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}}

/* Sélecteur de vue (Grandes lignes | TER) : grandes zones sans cadre, trait entre les deux */
[class*="st-key-vue-"] button,
[class*="st-key-vue-"] button:hover,
[class*="st-key-vue-"] button:focus,
[class*="st-key-vue-"] button:active {{
  border: none !important; box-shadow: none !important; border-radius: 0 !important;
  background: transparent !important; min-height: 3.2rem;;
}}
[class*="st-key-vue-"] button p {{
  font-family: 'Montserrat', sans-serif; font-size: 1.45rem !important; font-weight: 800;
  letter-spacing: -0.01em; color: #C4B3C0;
  white-space: nowrap; overflow: visible; text-overflow: clip;
}}
[class*="st-key-vue-"] button div {{ overflow: visible !important; }}
[class*="st-key-vue-"] button:hover p {{ color: {SNCF_VIOLET}; }}
[class*="st-key-vue-"] button[kind="primary"] p,
[class*="st-key-vue-"] [data-testid="stBaseButton-primary"] p {{
  color: #1F1F1F;
}}
/* Texte de gauche collé à droite, texte de droite collé à gauche : trait centré entre les deux */
[class*="st-key-vue-"] [data-testid="stColumn"]:first-child button,
[class*="st-key-vue-"] [data-testid="column"]:first-child button {{
  justify-content: flex-end !important; padding-right: 2rem !important;
}}
[class*="st-key-vue-"] [data-testid="stColumn"]:last-child button,
[class*="st-key-vue-"] [data-testid="column"]:last-child button {{
  justify-content: flex-start !important; padding-left: 2rem !important;
}}
[class*="st-key-vue-"] [data-testid="stColumn"] + [data-testid="stColumn"],
[class*="st-key-vue-"] [data-testid="column"] + [data-testid="column"] {{
  border-left: 2px solid #E3D6E0;
}}

/* Cases à cocher : texte normal (annule le style des libellés de filtres) */
[data-testid="stCheckbox"] [data-testid="stWidgetLabel"] p,
[data-testid="stCheckbox"] label p {{
  font-family: inherit; font-size: 0.9rem !important; font-weight: 400;
  text-transform: none; letter-spacing: normal; color: #1F1F1F;
}}

/* Listes à cocher : même largeur, hauteur et position que les listes déroulantes */
[class*="st-key-coches-"] {{ margin-top: 0.4rem; }}
[class*="st-key-coches-"] > div,
[class*="st-key-coches-"] [data-testid="stPopover"],
[class*="st-key-coches-"] [data-testid="stPopover"] > div {{
  width: 100% !important;
}}
[class*="st-key-coches-"] button {{
  width: 100% !important; min-height: 2.5rem; justify-content: space-between;
  background: #F6F1F5; border: none; font-weight: 400; font-size: 1rem;
  padding-left: 0.75rem; padding-right: 0.75rem;
}}

/* Encadrés aux couleurs SNCF */
.rf-construction, .rf-info {{
  border-left: 4px solid {SNCF_MAGENTA}; background: #F6F1F5; color: {SNCF_VIOLET};
  padding: 0.8rem 1rem; border-radius: 0.3rem; margin: 0.5rem 0;
}}

/* Menu latéral : titres de sections en petites majuscules grasses violettes, pages plus lisibles */
[data-testid="stNavSectionHeader"],
[data-testid="stNavSectionHeader"] * {{
  font-family: 'Montserrat', sans-serif; font-size: 0.8rem !important; font-weight: 700 !important;
  text-transform: uppercase; letter-spacing: 0.06em; color: {SNCF_VIOLET} !important;
}}
[data-testid="stSidebarNavLink"] span {{ font-size: 1rem; font-weight: 500; color: #1F1F1F; }}

/* État des données : bloc compact */
.rf-etat {{ font-size: 0.85rem; line-height: 1.8; }}
.rf-etat-titre {{
  font-family: 'Montserrat', sans-serif; font-size: 0.8rem; font-weight: 700;
  text-transform: uppercase; letter-spacing: 0.06em; color: {SNCF_VIOLET}; margin-bottom: 0.2rem;
}}
.rf-etat-ligne {{ cursor: help; }}
.rf-etat-collecte {{ font-size: 0.75rem; color: #7A6A76; margin-top: 0.3rem; }}

/* Pas de grisé pendant les recalculs : la page se met à jour sur place */
[data-stale="true"] {{ opacity: 1 !important; transition: none !important; }}

/* Barre de chargement : cadre fin et remplissage continu en dégradé SNCF */
.rf-chargement {{ margin: 2rem 0; max-width: 520px; }}
.rf-chargement-texte {{
  display: inline-block; font-family: 'Montserrat', sans-serif; font-size: 0.95rem;
  font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; margin-bottom: 0.5rem;
  background: linear-gradient(90deg, {SNCF_VIOLET}, {SNCF_MAGENTA}, {SNCF_ROUGE});
  -webkit-background-clip: text; background-clip: text; color: transparent;
}}
.rf-chargement-cadre {{
  height: 28px; padding: 4px; border: 2px solid;
  border-image: linear-gradient(90deg, {SNCF_VIOLET}, {SNCF_MAGENTA}, {SNCF_ROUGE}) 1;
}}
.rf-chargement-remplissage {{
  height: 100%; transition: width 0.3s ease;
  background: linear-gradient(90deg, {SNCF_VIOLET}, {SNCF_MAGENTA}, {SNCF_ROUGE});
}}

/* Tuiles KPI */
.rf-kpi {{
  background: #FFFFFF; border: 1px solid #EADFE7; border-radius: 0.8rem;
  box-shadow: inset 0 4px 0 0 {SNCF_MAGENTA}, 0 1px 3px rgba(130, 39, 111, 0.06);
  padding: 1.1rem 1.1rem 0.8rem; margin-top: 0.8rem; cursor: help;
}}
.rf-kpi-libelle {{
  font-family: 'Montserrat', sans-serif; font-size: 0.78rem; font-weight: 600;
  text-transform: uppercase; letter-spacing: 0.06em; color: {SNCF_VIOLET};
}}
.rf-kpi-valeur {{
  font-family: 'Montserrat', sans-serif; font-size: 2.3rem; font-weight: 800;
  color: #1F1F1F; line-height: 1.1; margin: 0.35rem 0 0.15rem;
}}
.rf-kpi-detail {{ font-size: 0.8rem; color: #7A6A76; margin-bottom: 0.5rem; }}
.rf-kpi-ecart {{
  display: flex; justify-content: space-between; font-size: 0.85rem;
  border-top: 1px solid #F1E8EE; padding-top: 0.35rem; margin-top: 0.35rem;
}}
.rf-ref {{ color: #7A6A76; }}
.rf-bon {{ color: #1B873F; font-weight: 600; }}
.rf-mauvais {{ color: {SNCF_ROUGE}; font-weight: 600; }}
.rf-neutre {{ color: #4A4A4A; font-weight: 600; }}s

/* Cartes de graphiques : même style que les tuiles KPI */
[class*="st-key-carte-"] {{
  background: #FFFFFF; border: 1px solid #EADFE7; border-radius: 0.8rem;
  box-shadow: inset 0 4px 0 0 {SNCF_MAGENTA}, 0 1px 3px rgba(130, 39, 111, 0.06);
  padding: 1rem 1.1rem 0.5rem; margin-top: 1rem;
}}
.rf-graph-titre {{
  font-family: 'Montserrat', sans-serif; font-size: 0.85rem; font-weight: 700;
  text-transform: uppercase; letter-spacing: 0.06em; color: {SNCF_VIOLET};
}}

/* Espace vertical entre deux blocs (ex. tuiles KPI et graphiques) */
.rf-espace {{ height: 2.5rem; }}

.rf-graph-note {{ font-size: 0.78rem; color: #7A6A76; margin-top: 0.15rem; }}

/* Alerte d'alimentation des données */
.rf-alerte {{
  border-left: 4px solid {SNCF_ROUGE}; background: #FDEDEC; color: #8A1A14;
  padding: 0.8rem 1rem; border-radius: 0.3rem; margin: 0 0 1rem;
}}

/* Boutons « pilules » (choix de l'indicateur) */
[class*="st-key-onglets-"] button {{
  border: none !important; border-radius: 2rem !important; background: #F6F1F5 !important; min-height: 2.4rem;
}}
[class*="st-key-onglets-"] button p {{
  font-family: 'Montserrat', sans-serif; font-size: 0.9rem !important; font-weight: 600; color: {SNCF_VIOLET};
}}
[class*="st-key-onglets-"] button[kind="primary"],
[class*="st-key-onglets-"] [data-testid="stBaseButton-primary"] {{ background: {SNCF_MAGENTA} !important; }}
[class*="st-key-onglets-"] button[kind="primary"] p,
[class*="st-key-onglets-"] [data-testid="stBaseButton-primary"] p {{ color: #FFFFFF; }}
</style>
"""

# --- Anciennes couleurs (graphique d'évolution de Romain, réutilisé plus tard) ---
# Palette catégorielle validée pour les daltoniens, utilisée dans un ORDRE FIXE.
# Slot 1 = ensemble du réseau ; slots 2 à 4 = éléments choisis dans le filtre.
COULEUR_ENSEMBLE = "#2a78d6"                          # bleu
COULEURS_SELECTION = ["#eb6834", "#1baf7a", "#eda100"]  # orange, vert d'eau, jaune
GRIS_ANNOTATION = "rgba(128, 128, 128, 0.15)"

ENSEMBLE = "Ensemble du réseau"
MAX_SELECTION = len(COULEURS_SELECTION)

INDICATEURS = {
    "Régularité": ("taux_regularite", "% de trains à l'heure parmi ceux qui ont circulé"),
    "Annulations": ("taux_annulation", "% de trains annulés parmi les trains prévus"),
}

MOIS_FR = ["janv.", "févr.", "mars", "avr.", "mai", "juin",
           "juil.", "août", "sept.", "oct.", "nov.", "déc."]


# =============================================================================
# FORMATAGE (à la française : virgule décimale, espace pour les milliers)
# =============================================================================

def mois_fr(date: pd.Timestamp) -> str:
    return f"{MOIS_FR[date.month - 1]} {date.year}"


def date_fr(date: pd.Timestamp) -> str:
    return f"{date.day} {MOIS_FR[date.month - 1]} {date.year}"


def pct(valeur: float) -> str:
    return f"{valeur:.1f} %".replace(".", ",")


def entier(valeur: float) -> str:
    return f"{int(valeur):,}".replace(",", " ")


# =============================================================================
# EN-TÊTE, ENCADRÉS ET PIED DE PAGE (toutes les pages)
# =============================================================================

def appliquer_style() -> None:
    """Charge la feuille de style commune (à appeler une fois, dans app.py)."""
    st.markdown(STYLE, unsafe_allow_html=True)


def afficher_en_tete() -> None:
    """Nom du tableau de bord en haut de chaque page, texte en dégradé SNCF."""
    st.markdown('<div class="rf-en-tete">Tableau de bord – Régularité trains SNCF</div>', unsafe_allow_html=True)


def titre_page(titre: str) -> None:
    """Titre de la page dans un bandeau en dégradé SNCF."""
    st.markdown(f'<div class="rf-bandeau"><div class="rf-titre">{titre}</div></div>', unsafe_allow_html=True)


def en_construction() -> None:
    """Encadré « page en construction », aux couleurs SNCF."""
    st.markdown('<div class="rf-construction">Page en construction.</div>', unsafe_allow_html=True)


def encadre_info(texte: str) -> None:
    """Message d'information aux couleurs SNCF (ex. pas de données pour ce mois)."""
    st.markdown(f'<div class="rf-info">{texte}</div>', unsafe_allow_html=True)


def afficher_pied_de_page() -> None:
    """Mention de la source, obligatoire avec la licence ODbL."""
    st.divider()
    portail = CONFIG.get("SOURCE_PORTAIL_URL", "https://data.sncf.com")
    st.caption(
        f"Source : [SNCF Open Data]({portail}), licence ODbL. "
        "Projet étudiant réalisé à partir des données ouvertes, sans lien officiel avec la SNCF."
    )


# =============================================================================
# CHARGEMENT (barre de progression au premier affichage)
# =============================================================================

def barre_chargement(zone, avancement: float, texte: str) -> None:
    """Dessine la barre de chargement dans une zone réservée (st.empty)."""
    zone.markdown(
        f'<div class="rf-chargement"><div class="rf-chargement-texte">{texte}</div>'
        f'<div class="rf-chargement-cadre">'
        f'<div class="rf-chargement-remplissage" style="width: {avancement:.0%}"></div>'
        f'</div></div>',
        unsafe_allow_html=True,
    )


def precharger_donnees() -> None:
    """Écran de chargement au premier affichage de la session.

    Les étapes sont réelles. Chacune occupe au moins sa part de la durée minimale
    (CHARGEMENT_DUREE_MIN dans config.env), pour que la barre soit visible.
    Si le chargement est plus long, la barre suit le vrai rythme. Ensuite tout
    est en cache et la barre n'apparaît plus.
    """
    if st.session_state.get("donnees_chargees"):
        return
    duree_min = float(CONFIG.get("CHARGEMENT_DUREE_MIN", 1.0))
    zone = st.empty()
    etapes = [
        ("Lecture des données de régularité", charger_regularite),
        ("Lecture de l'état d'alimentation", etat_alimentation),
        ("Préparation du mois du rapport", lambda: mois_par_defaut(charger_regularite())),
    ]
    debut = time.monotonic()
    for numero, (texte, fonction) in enumerate(etapes, start=1):
        barre_chargement(zone, (numero - 1) / len(etapes), f"{texte}…")
        fonction()
        attente = debut + duree_min * numero / len(etapes) - time.monotonic()
        if attente > 0:
            time.sleep(attente)
    barre_chargement(zone, 1, "Données prêtes")
    time.sleep(0.2)
    zone.empty()
    st.session_state["donnees_chargees"] = True


# =============================================================================
# ÉTAT DES DONNÉES (barre latérale, toutes les pages)
# =============================================================================

# Ordre d'affichage des services, partout dans le dashboard : grandes lignes d'abord
ORDRE_SERVICES = ["TGV", "Intercités", "TER"]
PASTILLES = {"À jour": "🟢", "En retard": "🟠", "Interrompu": "🔴"}


def afficher_etat_sidebar() -> None:
    """Bloc compact dans la barre latérale : une pastille par type de train.

    Le détail (statut, décalage, date SNCF) s'affiche au survol de chaque ligne.
    Tout est calculé à partir des données (etat_alimentation) : rien n'est écrit à la main.
    """
    etat = etat_alimentation()
    if etat is None:
        etat = etat.reindex([service for service in ORDRE_SERVICES if service in etat.index])
        st.sidebar.caption("État des données inconnu : relancez le pipeline (`bash run.sh`).")
        return

    lignes = []
    for type_train, ligne in etat.iterrows():
        maj = date_fr(ligne["date_maj_sncf"]) if pd.notna(ligne["date_maj_sncf"]) else "inconnue"
        infobulle = (
            f"Statut : {ligne['statut']}. Dernier mois publié : {mois_fr(ligne['dernier_mois'])}, "
            f"soit {ligne['decalage_mois']} mois de décalage avec aujourd'hui. "
            f"Jeu mis à jour par la SNCF le {maj}."
        )
        lignes.append(
            f'<div class="rf-etat-ligne" title="{html.escape(infobulle)}">'
            f'{PASTILLES[ligne["statut"]]} <b>{type_train}</b> · {mois_fr(ligne["dernier_mois"])}</div>'
        )
    collecte = pd.Timestamp(etat["date_collecte"].max())
    st.sidebar.markdown(
        '<div class="rf-etat"><div class="rf-etat-titre">État des données</div>'
        + "".join(lignes)
        + f'<div class="rf-etat-collecte">Dernière collecte : {date_fr(collecte)} à {collecte:%H:%M}</div></div>',
        unsafe_allow_html=True,
    )


def alerte_donnees_absentes(service: str, mois: pd.Timestamp, df_service: pd.DataFrame) -> None:
    """Message quand un service n'a aucune donnée pour le mois choisi.

    Rouge si le mois est postérieur aux dernières données ET que le flux est en
    retard ou interrompu (avec mention du ticket s'il est interrompu).
    Violet si le mois est antérieur au début des données.
    """
    premier, dernier = df_service["date"].min(), df_service["date"].max()
    if mois < premier:
        encadre_info(f"Aucune donnée {service} pour {mois_fr(mois)} : "
                     f"les données commencent en {mois_fr(premier)}.")
        return

    etat = etat_alimentation()
    statut = etat.loc[service, "statut"] if etat is not None and service in etat.index else "À jour"
    if statut == "À jour":
        encadre_info(f"Aucune donnée {service} pour {mois_fr(mois)}. "
                     f"Les dernières données publiées concernent {mois_fr(dernier)}.")
        return

    texte = (
        f"<b>{service} : aucune donnée pour {mois_fr(mois)}.</b> "
        f"Données non alimentées depuis {mois_fr(dernier)} ({etat.loc[service, 'decalage_mois']} mois de décalage)."
    )
    if statut == "Interrompu":
        texte += " Un ticket a été ouvert auprès de l'équipe Data Engineering."
    st.markdown(f'<div class="rf-alerte">{texte}</div>', unsafe_allow_html=True)


# =============================================================================
# FILTRES
# =============================================================================

def filtre_mois(df: pd.DataFrame) -> pd.Timestamp:
    """Sélecteur du mois du rapport (un seul mois), du plus récent au plus ancien."""
    mois = sorted(pd.to_datetime(df["date"].unique()), reverse=True)
    defaut = mois_par_defaut(df)
    choix = st.selectbox(
        "Mois du rapport", mois, index=mois.index(defaut),
        format_func=mois_fr, key="mois_rapport",
    )
    return pd.Timestamp(choix)

def filtre_periode(df: pd.DataFrame, fin_defaut: pd.Timestamp, cle: str,
                   nb_mois: int | None = 12) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Curseur « de… à… » entre le premier et le dernier mois disponibles de df.

    Par défaut : les nb_mois derniers mois jusqu'à fin_defaut, ramené au dernier
    mois disponible si le service s'arrête avant. nb_mois=None : tout l'historique.
    """
    mois = sorted(pd.to_datetime(df["date"].unique()))
    fin = max((m for m in mois if m <= fin_defaut), default=mois[-1])
    if nb_mois is None:
        debut = mois[0]
    else:
        debut = min(m for m in mois if m >= fin - pd.DateOffset(months=nb_mois - 1))
    debut, fin = st.select_slider(
        "Période", options=mois, value=(debut, fin), format_func=mois_fr, key=cle,
    )
    return pd.Timestamp(debut), pd.Timestamp(fin)


def choix_vue(options: list[str], cle: str) -> str:
    """Grand sélecteur de vue (ex. Grandes lignes | TER), sur les 2/3 de la largeur.

    Deux boutons sans cadre séparés par un trait ; l'option active est en noir,
    l'autre en gris. Chaque zone est proportionnelle à la longueur de son texte,
    pour que le trait tombe à mi-chemin entre les deux mots.
    Le choix est enregistré par un callback (on_click), exécuté AVANT l'affichage :
    la page n'est dessinée qu'une fois par clic.
    """
    st.session_state.setdefault(cle, options[0])

    def choisir(option: str) -> None:
        st.session_state[cle] = option

    zone, _ = st.columns([2, 1])
    with zone, st.container(key=f"vue-{cle}"):
        for colonne, option in zip(st.columns([len(o) + 8 for o in options]), options):
            with colonne:
                st.button(
                    option, key=f"{cle}__{option}", width="stretch",
                    type="primary" if st.session_state[cle] == option else "secondary",
                    on_click=choisir, args=(option,),
                )
    return st.session_state[cle]


def choix_onglets(libelle: str, options: list[str], cle: str) -> str:
    """Petits boutons « pilules » pour choisir une option (ex. l'indicateur affiché).

    Option active en magenta. Le choix est enregistré par un callback (on_click),
    exécuté avant l'affichage : la page n'est dessinée qu'une fois par clic.
    """
    st.session_state.setdefault(cle, options[0])

    def choisir(option: str) -> None:
        st.session_state[cle] = option

    st.markdown(f'<p class="rf-label">{libelle}</p>', unsafe_allow_html=True)
    zone, _ = st.columns([1, 1])
    with zone, st.container(key=f"onglets-{cle}"):
        for colonne, option in zip(st.columns(len(options)), options):
            with colonne:
                st.button(
                    option, key=f"{cle}__{option}", width="stretch",
                    type="primary" if st.session_state[cle] == option else "secondary",
                    on_click=choisir, args=(option,),
                )
    return st.session_state[cle]


def coches_actuelles(cle: str, options: list[str]) -> list[str]:
    """Options cochées d'un filtre_coches, lues AVANT de l'afficher (cochées par défaut).

    Sert aux filtres liés : la liste d'un filtre dépend de ce qui est coché dans l'autre.
    """
    return [option for option in options if st.session_state.get(f"{cle}__{option}", True)]


def filtre_coches(libelle: str, options: list[str], cle: str) -> list[str]:
    """Liste déroulante à cocher, avec une case « Tout ». Tout est coché par défaut.

    Renvoie les options cochées. Le bouton affiche un résumé de la sélection
    (« Toutes », « Bretagne », « 3 sélectionnées »…) au lieu d'étiquettes à croix.
    """
    cle_tout = f"{cle}__tout"
    cles = {option: f"{cle}__{option}" for option in options}
    for k in (cle_tout, *cles.values()):
        st.session_state.setdefault(k, True)

    # Les options peuvent changer (filtres liés) : « Tout » reflète la liste ACTUELLE
    st.session_state[cle_tout] = all(st.session_state[k] for k in cles.values())

    def basculer_tout() -> None:      # « Tout » coche ou décoche toutes les cases
        for k in cles.values():
            st.session_state[k] = st.session_state[cle_tout]

    def mettre_a_jour_tout() -> None:  # « Tout » reste coché seulement si tout l'est
        st.session_state[cle_tout] = all(st.session_state[k] for k in cles.values())

    coches = [option for option, k in cles.items() if st.session_state[k]]
    if len(coches) == len(options):
        resume = "Toutes"
    elif not coches:
        resume = "Aucune"
    elif len(coches) == 1:
        resume = coches[0]
    else:
        resume = f"{len(coches)} sélectionnées"

    st.markdown(f'<p class="rf-label">{libelle}</p>', unsafe_allow_html=True)
    # Le conteneur « coches-… » permet au CSS d'élargir le bouton à toute la colonne
    with st.container(key=f"coches-{cle}"), st.popover(resume):
        st.checkbox("Tout", key=cle_tout, on_change=basculer_tout)
        for option, k in cles.items():
            st.checkbox(option, key=k, on_change=mettre_a_jour_tout)
    return coches


def filtres_gares(liaisons: pd.DataFrame, cle: str, col_depart, col_arrivee) -> pd.DataFrame:
    """Filtres « Gare de départ » et « Gare d'arrivée » liés l'un à l'autre.

    liaisons : lignes du service et du mois choisis (colonnes gare_depart, gare_arrivee).
    Chaque liste ne propose que les gares compatibles avec ce qui est coché dans l'autre.
    Renvoie les lignes des liaisons sélectionnées.
    """
    cle_dep, cle_arr = f"{cle}_depart", f"{cle}_arrivee"
    tous_departs = sorted(liaisons["gare_depart"].unique())
    toutes_arrivees = sorted(liaisons["gare_arrivee"].unique())

    # Ce qui est coché dans chaque filtre (état actuel, avant affichage)
    arrivees_cochees = coches_actuelles(cle_arr, toutes_arrivees)
    departs_coches = coches_actuelles(cle_dep, tous_departs)

    # Départs proposés : ceux qui mènent à une arrivée cochée, et inversement
    options_dep = sorted(liaisons.loc[liaisons["gare_arrivee"].isin(arrivees_cochees), "gare_depart"].unique())
    options_arr = sorted(liaisons.loc[liaisons["gare_depart"].isin(departs_coches), "gare_arrivee"].unique())

    with col_depart:
        departs = filtre_coches("Gare de départ", options_dep, cle=cle_dep)
    with col_arrivee:
        arrivees = filtre_coches("Gare d'arrivée", options_arr, cle=cle_arr)

    return liaisons[liaisons["gare_depart"].isin(departs) & liaisons["gare_arrivee"].isin(arrivees)]


# =============================================================================
# TUILES KPI (Synthèse du mois)
# =============================================================================

# (libellé, colonne, mode d'écart, sens, aide)
#   mode : "pt" = écart en points (taux) ; "pct" = écart relatif en % (volume)
#   sens : +1 = une hausse est bonne ; -1 = une hausse est mauvaise ; 0 = neutre
KPIS = [
    ("Trains prévus", "trains_prevus", "pct", 0,
     "Nombre de trains programmés dans le mois, sur la sélection."),
    ("Régularité", "taux_regularite", "pt", +1,
     "Part des trains arrivés à l'heure parmi ceux qui ont circulé (indicateur officiel SNCF)."),
    ("En retard", "taux_retard", "pt", -1,
     "Part des trains prévus arrivés en retard (seuil selon le service : voir le glossaire)."),
    ("Annulés", "taux_annulation", "pt", -1,
     "Part des trains prévus qui ont été annulés."),
]


def _ecart(actuel: pd.Series, reference: pd.Series | None, colonne: str, mode: str, sens: int) -> tuple[str, str]:
    """Texte de l'écart (« ▲ +0,8 pt ») et classe CSS de sa couleur (bon / mauvais / neutre).

    mode : "pt" (écart en points), "pct" (écart relatif en %), "min" (écart en minutes).
    """
    if reference is None or pd.isna(reference[colonne]) or pd.isna(actuel[colonne]) or reference[colonne] == 0:
        return "non disponible", "rf-neutre"
    ecart = actuel[colonne] - reference[colonne]
    if mode == "pct":
        ecart = ecart / reference[colonne] * 100
    ecart = round(ecart, 1)
    unite = {"pt": "pt", "pct": "%", "min": "min"}[mode]
    texte = f"{ecart:+.1f} {unite}".replace(".", ",")
    fleche = "▲" if ecart > 0 else "▼" if ecart < 0 else "="
    if sens == 0 or ecart == 0:
        classe = "rf-neutre"
    else:
        classe = "rf-bon" if ecart * sens > 0 else "rf-mauvais"
    return f"{fleche} {texte}", classe


def _tuile(colonne_page, libelle: str, valeur: str, detail: str, aide: str,
           actuel: pd.Series, references: list, colonne: str, mode: str, sens: int) -> None:
    """Dessine une tuile KPI : libellé, valeur, détail, puis une ligne d'écart par mois de référence."""
    lignes_ecart = ""
    for nom_reference, reference in references:
        texte, classe = _ecart(actuel, reference, colonne, mode, sens)
        lignes_ecart += (
            f'<div class="rf-kpi-ecart"><span class="rf-ref">{nom_reference}</span>'
            f'<span class="{classe}">{texte}</span></div>'
        )
    colonne_page.markdown(
        f'<div class="rf-kpi" title="{html.escape(aide)}">'
        f'<div class="rf-kpi-libelle">{libelle}</div>'
        f'<div class="rf-kpi-valeur">{valeur}</div>'
        f'<div class="rf-kpi-detail">{detail}</div>'
        f'{lignes_ecart}</div>',
        unsafe_allow_html=True,
    )


def _references(fonction, df_selection: pd.DataFrame, mois: pd.Timestamp) -> list:
    """Indicateurs de M-1 et N-1 (même fonction de calcul, même périmètre)."""
    m_1, n_1 = mois - pd.DateOffset(months=1), mois - pd.DateOffset(years=1)
    return [(f"M-1 · {mois_fr(m_1)}", fonction(df_selection, m_1)),
            (f"N-1 · {mois_fr(n_1)}", fonction(df_selection, n_1))]


def afficher_tuiles(df_selection: pd.DataFrame, mois: pd.Timestamp, detail_volume: str) -> None:
    """Synthèse : 4 tuiles KPI du mois, comparées à M-1 et N-1 sur le MÊME périmètre."""
    actuel = indicateurs_mois(df_selection, mois)
    if actuel is None:
        encadre_info("Aucune donnée pour cette sélection ce mois-ci.")
        return
    references = _references(indicateurs_mois, df_selection, mois)
    details = {
        "trains_prevus": detail_volume,
        "taux_regularite": f"{entier(actuel['trains_a_l_heure'])} à l'heure sur {entier(actuel['trains_circules'])} circulés",
        "taux_retard": f"{entier(actuel['trains_en_retard'])} trains en retard",
        "taux_annulation": f"{entier(actuel['trains_annules'])} trains annulés",
    }
    for colonne_page, (libelle, colonne, mode, sens, aide) in zip(st.columns(4), KPIS):
        valeur = entier(actuel[colonne]) if mode == "pct" else pct(actuel[colonne])
        _tuile(colonne_page, libelle, valeur, details[colonne], aide, actuel, references, colonne, mode, sens)


# (libellé, colonne, mode d'écart, sens, aide) — tuiles de la page Détails TGV
KPIS_RETARDS = [
    ("Trains en retard", "trains_en_retard", "pct", -1,
     "Trains arrivés en retard (seuil de 5, 10 ou 15 min selon la durée du trajet)."),
    ("Retard moyen", "retard_moyen_min", "min", -1,
     "Retard moyen à l'arrivée des trains en retard, en minutes (moyenne pondérée par liaison)."),
    ("Retards > 30 min", "part_sup_30", "pt", -1,
     "Part des trains en retard arrivés avec plus de 30 minutes de retard."),
    ("Retards > 60 min", "part_sup_60", "pt", -1,
     "Part des trains en retard arrivés avec plus de 60 minutes de retard."),
]


def afficher_tuiles_retards(df_selection: pd.DataFrame, mois: pd.Timestamp, detail_volume: str) -> None:
    """Détails TGV : 4 tuiles sur les retards du mois, comparées à M-1 et N-1 sur le MÊME périmètre."""
    actuel = indicateurs_retards_mois(df_selection, mois)
    if actuel is None:
        encadre_info("Aucune donnée pour cette sélection ce mois-ci.")
        return
    references = _references(indicateurs_retards_mois, df_selection, mois)
    valeurs = {
        "trains_en_retard": entier(actuel["trains_en_retard"]),
        "retard_moyen_min": f"{actuel['retard_moyen_min']:.1f} min".replace(".", ","),
        "part_sup_30": pct(actuel["part_sup_30"]),
        "part_sup_60": pct(actuel["part_sup_60"]),
    }
    details = {
        "trains_en_retard": detail_volume,
        "retard_moyen_min": "par train en retard",
        "part_sup_30": f"{entier(actuel['retards_sup_30'])} trains",
        "part_sup_60": f"{entier(actuel['retards_sup_60'])} trains",
    }
    for colonne_page, (libelle, colonne, mode, sens, aide) in zip(st.columns(4), KPIS_RETARDS):
        _tuile(colonne_page, libelle, valeurs[colonne], details[colonne], aide, actuel, references, colonne, mode, sens)

# --- Répartition des trains prévus (donut) -----------------------------------
# Couleurs vérifiées (lisibilité + daltonisme) ; chaque part porte aussi son % écrit.
COULEURS_DEVENIR = {"À l'heure": "#82276F", "En retard": "#D98CC2", "Annulés": "#B5121B"}


def afficher_donut(df_selection: pd.DataFrame, mois: pd.Timestamp) -> None:
    """Donut : que sont devenus les trains prévus du mois (à l'heure, en retard, annulés) ?"""
    actuel = indicateurs_mois(df_selection, mois)
    if actuel is None:
        return
    valeurs = [actuel["trains_a_l_heure"], actuel["trains_en_retard"], actuel["trains_annules"]]

    fig = go.Figure(go.Pie(
        labels=list(COULEURS_DEVENIR), values=valeurs, hole=0.62,
        sort=False, direction="clockwise", rotation=90,
        marker=dict(colors=list(COULEURS_DEVENIR.values()), line=dict(color="#FFFFFF", width=2)),
        texttemplate="%{percent:.1%}", textposition="outside",
        textfont=dict(size=13, color="#1F1F1F"),
        hovertemplate="<b>%{label}</b><br>%{value:,.0f} trains<br>%{percent:.1%}<extra></extra>",
    ))
    fig.add_annotation(
        text=f"<b>{entier(actuel['trains_prevus'])}</b><br>trains prévus", showarrow=False,
        font=dict(size=16, family="Montserrat, sans-serif", color="#1F1F1F"),
    )
    fig.update_layout(
        height=380, margin=dict(l=50, r=50, t=20, b=20), separators=", ",
        font=dict(family="Montserrat, sans-serif", color="#1F1F1F"),
        legend=dict(orientation="h", y=-0.08, x=0.5, xanchor="center"),
    )

    with st.container(key="carte-donut"):
        st.markdown('<div class="rf-graph-titre">Répartition des trains prévus</div>', unsafe_allow_html=True)
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

def afficher_classement(df_mois: pd.DataFrame, colonne: str, titre: str,
                        mises_en_avant: list[str] | None = None, max_barres: int | None = None) -> None:
    """Barres 100 % empilées (à l'heure / en retard / annulés), de la moins à la plus régulière.

    df_mois : lignes du mois à classer. colonne : « region » ou « perimetre » (liaison).
    mises_en_avant : entités sélectionnées ; les autres sont estompées (None = aucune).
    max_barres : ne garder que les N moins régulières (None = toutes).
    """
    seuil = int(CONFIG.get("CLASSEMENT_VOLUME_MIN", 50))
    repartition = repartition_par_entite(df_mois, colonne)
    repartition = repartition[repartition["trains_prevus"] >= seuil]
    if max_barres:
        repartition = repartition.head(max_barres)

    with st.container(key="carte-classement"):
        st.markdown(
            f'<div class="rf-graph-titre">{titre}</div>'
            f'<div class="rf-graph-note">Classement sur la part de trains à l\'heure. '
            f'Seuls les périmètres d\'au moins {seuil} trains prévus dans le mois sont classés.</div>',
            unsafe_allow_html=True,
        )
        if repartition.empty:
            encadre_info("Aucun périmètre à classer pour cette sélection.")
            return

        opacite = [1.0 if mises_en_avant is None or entite in mises_en_avant else 0.25
                   for entite in repartition[colonne]]
        parts = ["part_a_l_heure", "part_en_retard", "part_annules"]
        fig = go.Figure()
        for (nom, couleur), part in zip(COULEURS_DEVENIR.items(), parts):
            texte = dict(texttemplate="%{x:.1f} %", textposition="inside", insidetextanchor="start",
                         textfont=dict(color="#FFFFFF", size=12)) if part == "part_a_l_heure" else {}
            fig.add_trace(go.Bar(
                y=repartition[colonne], x=repartition[part], name=nom, orientation="h",
                marker=dict(color=couleur, opacity=opacite, line=dict(color="#FFFFFF", width=2)),
                customdata=repartition[["trains_prevus"]],
                hovertemplate=f"<b>%{{y}}</b><br>{nom} : %{{x:.1f}} %"
                              "<br>%{customdata[0]:,.0f} trains prévus<extra></extra>",
                **texte,
            ))
        fig.update_layout(
            barmode="stack", bargap=0.35, height=110 + 34 * len(repartition),
            margin=dict(l=10, r=10, t=40, b=30), separators=", ",
            font=dict(family="Montserrat, sans-serif", color="#1F1F1F", size=12),
            legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0),
            xaxis=dict(range=[0, 100], ticksuffix=" %", showgrid=True, gridcolor="#F1E8EE", zeroline=False),
            yaxis=dict(autorange="reversed", automargin=True, title=None),
        )
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


# =============================================================================
# DÉTAILS TGV (causes et durée des retards)
# =============================================================================

# cause : (libellé, responsable, couleur) — couleurs vérifiées (lisibilité + daltonisme)
CAUSES_AFFICHAGE = {
    "cause_infrastructure": ("Infrastructure", "SNCF Réseau", "#1757AC"),
    "cause_gestion_trafic": ("Gestion du trafic", "SNCF Réseau", "#519CED"),
    "cause_materiel_roulant": ("Matériel roulant", "Transporteur", "#82276F"),
    "cause_gestion_gare": ("Gestion en gare", "Transporteur", "#D06BA8"),
    "cause_prise_en_charge_voyageurs": ("Prise en charge des voyageurs", "Voyageurs", "#F2A600"),
    "cause_externe": ("Causes externes", "Externe", "#00B894"),
}
# Durée des retards : une seule teinte, du clair (court) au foncé (long)
COULEURS_DUREES = ["#E7B8D5", "#C96BA6", "#A8197D", "#5E0F45"]


def afficher_donut_causes(df_mois: pd.DataFrame) -> None:
    """Donut : répartition des causes des retards de plus de 15 min, couleurs par responsable."""
    with st.container(key="carte-causes"):
        st.markdown(
            '<div class="rf-graph-titre">Causes des retards de plus de 15 min</div>'
            '<div class="rf-graph-note">Chaque liaison pèse selon son nombre de retards. '
            'Responsables : regroupement indicatif.</div>',
            unsafe_allow_html=True,
        )
        resultat = repartition_causes(df_mois)
        if resultat is None:
            encadre_info("Causes non renseignées pour cette sélection.")
            return
        parts, nb_retards = resultat
        libelles = [f"{libelle} · {responsable}" for libelle, responsable, _ in CAUSES_AFFICHAGE.values()]
        fig = go.Figure(go.Pie(
            labels=libelles, values=[parts[cause] for cause in CAUSES_AFFICHAGE], hole=0.6,
            sort=False, direction="clockwise", rotation=90,
            marker=dict(colors=[couleur for *_, couleur in CAUSES_AFFICHAGE.values()],
                        line=dict(color="#FFFFFF", width=2)),
            texttemplate="%{percent:.0%}", textposition="outside", textfont=dict(size=12, color="#1F1F1F"),
            hovertemplate="<b>%{label}</b><br>%{percent:.1%} des retards > 15 min<extra></extra>",
        ))
        fig.add_annotation(
            text=f"<b>{entier(nb_retards)}</b><br>retards<br>> 15 min", showarrow=False,
            font=dict(size=14, family="Montserrat, sans-serif", color="#1F1F1F"),
        )
        fig.update_layout(
            height=440, margin=dict(l=40, r=40, t=20, b=20), separators=", ",
            font=dict(family="Montserrat, sans-serif", color="#1F1F1F", size=12),
            legend=dict(orientation="h", y=-0.1, x=0.5, xanchor="center"),
        )
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def afficher_durees(df_mois: pd.DataFrame) -> None:
    """Barres : part des trains en retard par tranche de durée (du plus court au plus long)."""
    with st.container(key="carte-durees"):
        st.markdown(
            '<div class="rf-graph-titre">Durée des retards</div>'
            '<div class="rf-graph-note">En % des trains en retard. Plus la couleur est foncée, '
            'plus le retard est long.</div>',
            unsafe_allow_html=True,
        )
        durees = repartition_durees(df_mois)
        if durees is None or durees.sum() == 0:
            encadre_info("Détail des durées indisponible pour cette sélection.")
            return
        parts = durees / durees.sum() * 100
        fig = go.Figure(go.Bar(
            y=list(durees.index), x=parts, orientation="h",
            marker=dict(color=COULEURS_DUREES, line=dict(color="#FFFFFF", width=2)),
            text=[f"{p:.1f} %".replace(".", ",") for p in parts], textposition="outside",
            textfont=dict(size=13, color="#1F1F1F"),
            customdata=durees.values,
            hovertemplate="<b>%{y}</b><br>%{customdata:,.0f} trains · %{x:.1f} %<extra></extra>",
        ))
        fig.update_layout(
            height=440, bargap=0.35, margin=dict(l=10, r=40, t=20, b=20), separators=", ",
            font=dict(family="Montserrat, sans-serif", color="#1F1F1F", size=13), showlegend=False,
            xaxis=dict(ticksuffix=" %", gridcolor="#F1E8EE", zeroline=False, range=[0, parts.max() * 1.2]),
            yaxis=dict(autorange="reversed", title=None),
        )
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        

# =============================================================================
# DYNAMIQUE (tendance et saisonnalité)
# =============================================================================

# Indicateur affiché : (colonne, définition)
INDICATEURS_DYNAMIQUE = {
    "Régularité": ("taux_regularite", "Part des trains arrivés à l'heure parmi ceux qui ont circulé"),
    "En retard": ("taux_retard", "Part des trains prévus arrivés en retard"),
    "Annulés": ("taux_annulation", "Part des trains prévus qui ont été annulés"),
}


def afficher_tendance(df_selection: pd.DataFrame, debut: pd.Timestamp, fin: pd.Timestamp, indicateur: str) -> None:
    """Courbe mensuelle (fine) + tendance lissée sur 12 mois (épaisse), sur la période choisie.

    Le lissage est calculé sur tout l'historique de la sélection, puis coupé à la période :
    chaque mois tient compte des 11 mois qui le précèdent, même s'ils sont avant la période.
    """
    colonne, definition = INDICATEURS_DYNAMIQUE[indicateur]
    with st.container(key="carte-tendance"):
        st.markdown(
            f'<div class="rf-graph-titre">Tendance : {indicateur.lower()}</div>'
            f'<div class="rf-graph-note">{definition}. Courbe fine : valeur de chaque mois. '
            'Courbe épaisse : cumul glissant sur 12 mois, qui gomme l\'effet des saisons.</div>',
            unsafe_allow_html=True,
        )
        if df_selection.empty:
            encadre_info("Aucune donnée pour cette sélection.")
            return

        mensuel = agreger(df_selection, ["date"]).sort_values("date")
        lisse = lisser_12_mois(mensuel)
        mensuel = mensuel[mensuel["date"].between(debut, fin)]
        lisse = lisse[lisse["date"].between(debut, fin)].dropna(subset=[colonne])

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=mensuel["date"], y=mensuel[colonne], name="Valeur mensuelle", mode="lines",
            line=dict(color="#D3A9C8", width=1.5), hovertemplate="%{y:.1f} %<extra>Mensuel</extra>",
        ))
        fig.add_trace(go.Scatter(
            x=lisse["date"], y=lisse[colonne], name="Tendance (lissée sur 12 mois)", mode="lines",
            line=dict(color=SNCF_VIOLET, width=3), hovertemplate="%{y:.1f} %<extra>Lissé 12 mois</extra>",
        ))

        # Repère : 1er confinement (mars à mai 2020), s'il est dans la période
        covid_debut, covid_fin = pd.Timestamp("2020-03-01"), pd.Timestamp("2020-05-31")
        if debut <= covid_fin and fin >= covid_debut:
            fig.add_vrect(
                x0=max(debut, covid_debut), x1=min(fin, covid_fin), fillcolor=GRIS_ANNOTATION,
                line_width=0, annotation_text="1er confinement", annotation_position="top left",
            )

        fig.update_layout(
            height=420, hovermode="x unified", margin=dict(l=10, r=10, t=30, b=10), separators=", ",
            font=dict(family="Montserrat, sans-serif", color="#1F1F1F", size=12),
            legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0),
            yaxis=dict(ticksuffix=" %", gridcolor="#F1E8EE", zeroline=False),
            xaxis=dict(showgrid=False, hoverformat="%m/%Y"),
        )
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


# Couleurs des années récentes : bien distinctes, vérifiées (lisibilité + daltonisme).
# Ordre fixe : la plus récente d'abord. Les années plus anciennes sont en gris.
COULEURS_ANNEES = ["#257DE0", "#F47230", "#00B894", "#F2A600", "#EE7FAC"]
GRIS_ANNEES_ANCIENNES = "#D9D2D7"


def afficher_saisonnalite(df_selection: pd.DataFrame, debut: pd.Timestamp, fin: pd.Timestamp, indicateur: str) -> None:
    """Une courbe par année (axe janv. → déc.).

    Les 5 années les plus récentes ont chacune une couleur distincte (la plus récente
    en trait épais) ; les plus anciennes sont en gris clair, en fond.
    """
    colonne, definition = INDICATEURS_DYNAMIQUE[indicateur]
    with st.container(key="carte-saisonnalite"):
        st.markdown(
            f'<div class="rf-graph-titre">Saisonnalité : {indicateur.lower()} mois par mois</div>'
            f'<div class="rf-graph-note">Une courbe par année : les {len(COULEURS_ANNEES)} plus récentes en couleur, '
            'les plus anciennes en gris. Cliquer sur une année dans la légende pour la masquer ou l\'afficher.</div>',
            unsafe_allow_html=True,
        )
        periode = df_selection[df_selection["date"].between(debut, fin)]
        if periode.empty:
            encadre_info("Aucune donnée pour cette sélection.")
            return

        mensuel = agreger(periode, ["annee", "mois"])   # comptages additionnés, taux recalculés
        annees = sorted(mensuel["annee"].unique())
        recentes = list(reversed(annees))[:len(COULEURS_ANNEES)]           # la plus récente d'abord
        couleur_de = {annee: couleur for annee, couleur in zip(recentes, COULEURS_ANNEES)}

        fig = go.Figure()
        for annee in annees:   # des plus anciennes aux plus récentes : les couleurs passent au premier plan
            serie = mensuel[mensuel["annee"] == annee].sort_values("mois")
            la_plus_recente = annee == annees[-1]
            if annee in couleur_de:
                trait = dict(color=couleur_de[annee], width=3.5 if la_plus_recente else 2.2)
            else:
                trait = dict(color=GRIS_ANNEES_ANCIENNES, width=1.2)
            fig.add_trace(go.Scatter(
                x=serie["mois"], y=serie[colonne], name=str(annee),
                mode="lines+markers" if la_plus_recente else "lines",
                line=trait, marker=dict(size=8),
                hovertemplate=f"{annee} · %{{y:.1f}} %<extra></extra>",
            ))

        # Nom de l'année la plus récente en bout de courbe
        derniere = mensuel[mensuel["annee"] == annees[-1]].sort_values("mois").iloc[-1]
        fig.add_annotation(
            x=derniere["mois"], y=derniere[colonne], text=f"<b>{annees[-1]}</b>",
            xanchor="left", xshift=8, showarrow=False, font=dict(color="#1F1F1F", size=12),
        )
        fig.update_layout(
            height=440, hovermode="closest", margin=dict(l=10, r=10, t=30, b=10), separators=", ",
            font=dict(family="Montserrat, sans-serif", color="#1F1F1F", size=12),
            legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, traceorder="reversed"),
            xaxis=dict(tickmode="array", tickvals=list(range(1, 13)), ticktext=MOIS_FR,
                       showgrid=False, range=[0.7, 12.6]),
            yaxis=dict(ticksuffix=" %", gridcolor="#F1E8EE", zeroline=False),
        )
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


# =============================================================================
# TABLEAU DE DONNÉES (page Données)
# =============================================================================

COLONNES_TABLEAU = {
    "gare_depart": "Gare de départ", "gare_arrivee": "Gare d'arrivée", "region": "Région",
    "trains_prevus": "Trains prévus", "trains_circules": "Trains circulés", "trains_a_l_heure": "Trains à l'heure",
    "taux_regularite": "Régularité (%)", "trains_en_retard": "Trains en retard", "taux_retard": "En retard (%)",
    "trains_annules": "Trains annulés", "taux_annulation": "Annulés (%)",
}


def preparer_tableau(lignes: pd.DataFrame, service: str) -> pd.DataFrame:
    """Une ligne par liaison (ou région) : trains ADDITIONNÉS sur la période, taux recalculés.

    Trié de la régularité la plus faible à la plus forte (les liaisons à problème en haut).
    """
    lieux = ["region"] if service == "TER" else ["gare_depart", "gare_arrivee"]
    tableau = agreger(lignes, lieux)   # somme des comptages, puis taux recalculés
    tableau = tableau.assign(
        trains_a_l_heure=tableau["trains_circules"] - tableau["trains_en_retard"],
        taux_retard=tableau["trains_en_retard"] / tableau["trains_prevus"] * 100,
    )
    colonnes = [*lieux, "trains_prevus", "trains_circules", "trains_a_l_heure", "taux_regularite",
                "trains_en_retard", "taux_retard", "trains_annules", "taux_annulation"]
    return tableau.sort_values("taux_regularite")[colonnes].round(1).rename(columns=COLONNES_TABLEAU)


def afficher_tableau(lignes: pd.DataFrame, service: str, nb_total: int) -> None:
    """Tableau agrégé sur la période, dans une carte : nombres à la française, tri au clic."""
    with st.container(key="carte-tableau"):
        if lignes.empty:
            encadre_info("Aucune ligne pour cette sélection.")
            return
        tableau = preparer_tableau(lignes, service)
        unite = "régions" if service == "TER" else "liaisons"
        st.markdown(
            f'<div class="rf-graph-titre">{entier(len(tableau))} {unite} sur {entier(nb_total)}</div>'
            '<div class="rf-graph-note">Trains additionnés sur la période, taux recalculés. '
            'Régularité la plus faible en haut ; cliquer sur un en-tête de colonne pour trier.</div>',
            unsafe_allow_html=True,
        )
        config = {
            nom: st.column_config.NumberColumn(format="localized")
            for nom in tableau.columns if pd.api.types.is_numeric_dtype(tableau[nom])
        }
        st.dataframe(tableau, hide_index=True, width="stretch", height=520, column_config=config)



# =============================================================================
# ANCIENS BLOCS DE ROMAIN (pages par type de train), réutilisés pour la page Dynamique
# =============================================================================

def afficher_filtres(df_type: pd.DataFrame, df_dim: pd.DataFrame, type_train: str):
    """Filtres sur une ligne, au-dessus des graphiques.

    Renvoie (début, fin, sélection, indicateur, lissage).
    """
    mois = sorted(df_type["date"].unique())
    libelle = LIBELLE_DIMENSION[DIMENSION[type_train]]

    col_periode, col_selection = st.columns([3, 2])
    with col_periode:
        debut, fin = st.select_slider(
            "Période", options=mois, value=(mois[0], mois[-1]),
            format_func=lambda d: mois_fr(pd.Timestamp(d)), key=f"periode_{type_train}",
        )
    with col_selection:
        selection = st.multiselect(
            f"{libelle} à comparer (max. {MAX_SELECTION})",
            options=sorted(df_dim["entite"].dropna().unique()),
            max_selections=MAX_SELECTION, key=f"selection_{type_train}",
            placeholder="Choisir…",
        )

    col_indicateur, col_lissage = st.columns([3, 2])
    with col_indicateur:
        indicateur = st.radio(
            "Indicateur", list(INDICATEURS), horizontal=True, key=f"indicateur_{type_train}",
        )
    with col_lissage:
        lissage = st.toggle(
            "Lisser sur 12 mois", key=f"lissage_{type_train}",
            help="Cumul glissant sur 12 mois : gomme l'effet des saisons pour voir la tendance.",
        )
    return pd.Timestamp(debut), pd.Timestamp(fin), selection, indicateur, lissage


def couleurs_stables(selection: list[str], type_train: str) -> dict[str, str]:
    """Attribue une couleur à chaque élément choisi, et la lui GARDE.

    Retirer un élément du filtre ne doit pas repeindre les autres : chaque
    élément garde sa couleur tant qu'il reste sélectionné.
    """
    cle = f"couleurs_{type_train}"
    attribuees: dict[str, str] = st.session_state.setdefault(cle, {})
    for entite in list(attribuees):
        if entite not in selection:
            del attribuees[entite]
    for entite in selection:
        if entite not in attribuees:
            libre = next(c for c in COULEURS_SELECTION if c not in attribuees.values())
            attribuees[entite] = libre
    return attribuees


def afficher_kpis(df_type: pd.DataFrame, debut: pd.Timestamp, fin: pd.Timestamp) -> None:
    """4 encadrés sur la période choisie, comparés à la même période un an plus tôt."""
    periode = df_type[df_type["date"].between(debut, fin)]
    un_an = pd.DateOffset(years=1)
    precedente = df_type[df_type["date"].between(debut - un_an, fin - un_an)]

    actuel, avant = total(periode), total(precedente)
    # On ne compare que si l'année précédente couvre autant de mois
    comparable = avant is not None and precedente["date"].nunique() == periode["date"].nunique()

    def ecart(colonne: str, unite: str) -> str | None:
        if not comparable:
            return None
        diff = actuel[colonne] - avant[colonne]
        if unite == "pt":
            return f"{diff:+.1f} pt sur un an".replace(".", ",")
        return f"{diff / avant[colonne] * 100:+.1f} % sur un an".replace(".", ",")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        "Régularité", pct(actuel["taux_regularite"]), ecart("taux_regularite", "pt"),
        help="Part des trains arrivés à l'heure parmi ceux qui ont circulé.", border=True,
    )
    c2.metric(
        "Annulations", pct(actuel["taux_annulation"]), ecart("taux_annulation", "pt"),
        delta_color="inverse", help="Part des trains annulés parmi les trains prévus.", border=True,
    )
    c3.metric(
        "Trains prévus", entier(actuel["trains_prevus"]), ecart("trains_prevus", "%"),
        delta_color="off", border=True,
    )
    c4.metric(
        "Trains en retard", entier(actuel["trains_en_retard"]), ecart("trains_en_retard", "%"),
        delta_color="inverse", border=True,
    )
    if not comparable:
        st.caption("Pas de comparaison sur un an : données de l'année précédente incomplètes.")


def _serie(df: pd.DataFrame, lissage: bool) -> pd.DataFrame:
    """Une série mensuelle (comptages additionnés, taux recalculés)."""
    mensuel = agreger(df, ["date"])
    return lisser_12_mois(mensuel) if lissage else mensuel


def afficher_evolution(df_type, df_dim, debut, fin, selection, indicateur, lissage, type_train):
    colonne, definition = INDICATEURS[indicateur]
    couleurs = couleurs_stables(selection, type_train)

    # Le lissage a besoin des 11 mois précédant la période : on filtre APRÈS le calcul.
    series = {ENSEMBLE: (_serie(df_type, lissage), COULEUR_ENSEMBLE)}
    for entite in selection:
        series[entite] = (_serie(df_dim[df_dim["entite"] == entite], lissage), couleurs[entite])

    fig = go.Figure()
    tableau = {}
    for nom, (serie, couleur) in series.items():
        serie = serie[serie["date"].between(debut, fin)].dropna(subset=[colonne])
        if serie.empty:
            continue
        tableau[nom] = serie.set_index("date")[colonne]
        fig.add_trace(go.Scatter(
            x=serie["date"], y=serie[colonne], name=nom, mode="lines",
            line=dict(width=2, color=couleur),
            hovertemplate="%{y:.1f} %<extra>" + nom + "</extra>",
        ))
        # Étiquette directe en bout de courbe (texte neutre, pas la couleur de la série)
        if len(series) <= 4:
            fig.add_annotation(
                x=serie["date"].iloc[-1], y=serie[colonne].iloc[-1], text=nom,
                xanchor="left", xshift=6, showarrow=False, font=dict(size=11),
            )

    # Repère : 1er confinement (mars à mai 2020), si visible sur la période
    covid_debut, covid_fin = pd.Timestamp("2020-03-01"), pd.Timestamp("2020-05-31")
    if debut <= covid_fin and fin >= covid_debut:
        fig.add_vrect(
            x0=max(debut, covid_debut), x1=min(fin, covid_fin), fillcolor=GRIS_ANNOTATION,
            line_width=0, annotation_text="1er confinement", annotation_position="top left",
        )

    fig.update_layout(
        title=f"{indicateur} : {definition}" + (" (cumul sur 12 mois)" if lissage else ""),
        hovermode="x unified", height=430, margin=dict(l=10, r=140, t=60, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0),
        yaxis=dict(title="%", ticksuffix=" %", showgrid=True, gridcolor="rgba(128,128,128,0.2)"),
        xaxis=dict(showgrid=False, hoverformat="%B %Y"),
    )
    st.plotly_chart(fig, width="stretch")

    with st.expander("Voir les données du graphique"):
        if tableau:
            donnees = pd.DataFrame(tableau).round(2)
            donnees.index = [mois_fr(d) for d in donnees.index]
            st.dataframe(donnees, width="stretch")
        else:
            st.write("Aucune donnée sur cette période.")


def afficher_page(type_train: str, introduction: str):
    """En-tête, filtres, KPI et évolution d'un type de train (ancienne page de Romain).

    Renvoie (données du type, début, fin) pour les blocs suivants de la page.
    """
    df = charger_regularite()
    df_type = donnees_type(df, type_train)
    df_dim = par_dimension(df_type, type_train)

    st.title(type_train)
    st.write(introduction)

    # Fraîcheur des données : calculée automatiquement, jamais écrite en dur
    dispo = disponibilite(df).loc[type_train]
    st.caption(f"Données disponibles de {mois_fr(dispo['debut'])} à {mois_fr(dispo['fin'])}.")
    if dispo["mois_de_retard"] >= 2:
        st.warning(
            f"La SNCF publie ces données avec retard : elles s'arrêtent {dispo['mois_de_retard']} mois "
            "avant celles des autres types de train. Comparez les périodes avec prudence."
        )

    debut, fin, selection, indicateur, lissage = afficher_filtres(df_type, df_dim, type_train)

    st.subheader("Indicateurs clés")
    afficher_kpis(df_type, debut, fin)

    st.subheader("Évolution")
    afficher_evolution(df_type, df_dim, debut, fin, selection, indicateur, lissage, type_train)

    return df_type, debut, fin