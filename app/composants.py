"""
composants.py — Blocs communs aux pages TER, Intercités et TGV :
filtres, indicateurs clés (KPI) et graphique d'évolution.

Chaque page appelle afficher_page("TER"), etc. : le code est écrit une
seule fois et les 3 pages restent identiques dans leur structure.
"""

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
    lisser_12_mois,
    par_dimension,
    total,
)

# --- Couleurs -----------------------------------------------------------------
# --- Palette SNCF (approchée à partir du dégradé du logo) ---------------------
SNCF_VIOLET = "#82276F"
SNCF_MAGENTA = "#A8197D"
SNCF_ROUGE = "#E2231A"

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
# EN-TÊTE ET PIED DE PAGE (toutes les pages)
# =============================================================================
def afficher_en_tete() -> None:
    """Nom du tableau de bord en haut de chaque page, texte en dégradé SNCF."""
    st.markdown(
        f"""<div style="display: inline-block; font-size: 2.2rem; font-weight: 800;
                        line-height: 1.15; margin-bottom: 0.8rem;
                        background: linear-gradient(90deg, {SNCF_VIOLET}, {SNCF_MAGENTA}, {SNCF_ROUGE});
                        -webkit-background-clip: text; background-clip: text; color: transparent;">
              Tableau de bord – Régularité trains SNCF
            </div>""",
        unsafe_allow_html=True,
    )


def titre_page(titre: str, question: str) -> None:
    """Titre de la page dans un bandeau en dégradé SNCF, avec la question à laquelle elle répond."""
    st.markdown(
        f"""<div style="background: linear-gradient(90deg, {SNCF_VIOLET}, {SNCF_MAGENTA}, {SNCF_ROUGE});
                        color: white; padding: 0.9rem 1.2rem; border-radius: 0.6rem; margin-bottom: 1rem;">
              <div style="font-size: 1.8rem; font-weight: 700; line-height: 1.2;">{titre}</div>
              <div style="font-size: 1rem; opacity: 0.9; margin-top: 0.2rem;">{question}</div>
            </div>""",
        unsafe_allow_html=True,
    )


def en_construction() -> None:
    """Encadré « page en construction », aux couleurs SNCF."""
    st.markdown(
        f"""<div style="border-left: 4px solid {SNCF_MAGENTA}; background: #F6F1F5;
                        padding: 0.8rem 1rem; border-radius: 0.3rem; color: {SNCF_VIOLET};">
              Page en construction.
            </div>""",
        unsafe_allow_html=True,
    )


def afficher_pied_de_page() -> None:
    """Mention de la source, obligatoire avec la licence ODbL."""
    st.divider()
    portail = CONFIG.get("SOURCE_PORTAIL_URL", "https://data.sncf.com")
    st.caption(
        f"Source : [SNCF Open Data]({portail}), licence ODbL. "
        "Projet étudiant réalisé à partir des données ouvertes, sans lien officiel avec la SNCF."
    )


# =============================================================================
# ÉTAT DES DONNÉES (barre latérale, toutes les pages)
# =============================================================================

PASTILLES = {"À jour": "🟢", "En retard": "🟠", "Interrompu": "🔴"}


def afficher_etat_sidebar() -> None:
    """Une pastille par type de train : dernier mois publié et statut d'alimentation.

    Tout est calculé à partir des données (etat_alimentation) : rien n'est écrit à la main.
    """
    etat = etat_alimentation()
    with st.sidebar:
        st.markdown("**État des données**")
        if etat is None:
            st.caption("État inconnu : relancez le pipeline (`bash run.sh`).")
            return
        for type_train, ligne in etat.iterrows():
            maj = date_fr(ligne["date_maj_sncf"]) if pd.notna(ligne["date_maj_sncf"]) else "inconnue"
            st.markdown(
                f"{PASTILLES[ligne['statut']]} **{type_train}** · {mois_fr(ligne['dernier_mois'])}",
                help=(
                    f"Statut : {ligne['statut']}. Dernier mois publié : {mois_fr(ligne['dernier_mois'])}, "
                    f"soit {ligne['decalage_mois']} mois de décalage avec aujourd'hui. "
                    f"Jeu mis à jour par la SNCF le {maj}."
                ),
            )
        collecte = pd.Timestamp(etat["date_collecte"].max())
        st.caption(f"Dernière collecte : {date_fr(collecte)} à {collecte:%H:%M}")
        
# =============================================================================
# FILTRES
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


# =============================================================================
# INDICATEURS CLÉS (KPI)
# =============================================================================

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


# =============================================================================
# SÉRIE D'ÉVOLUTION
# =============================================================================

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


# =============================================================================
# PAGE COMPLÈTE D'UN TYPE DE TRAIN
# =============================================================================

def afficher_page(type_train: str, introduction: str):
    """En-tête, filtres, KPI et évolution d'un type de train.

    Renvoie (données du type, début, fin) pour les blocs suivants de la page
    (carte, causes…), afin qu'ils utilisent la même période.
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
