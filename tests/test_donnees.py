"""
test_donnees.py — Tests unitaires de app/donnees.py (calculs du dashboard)
et des petites fonctions de classement et de formatage de carte.py et composants.py.

Règle d'or vérifiée ici : les taux ne sont jamais moyennés. On additionne les
comptages, puis on recalcule les taux.
Lancement : python -m pytest
"""

import math

import pandas as pd
import pytest

import carte
import composants
import donnees


def lignes(*valeurs: tuple, **colonnes) -> pd.DataFrame:
    """DataFrame de comptages : (prévus, circulés, annulés, en retard) par ligne."""
    df = pd.DataFrame(valeurs, columns=donnees.COMPTAGES)
    return df.assign(**colonnes)


# =============================================================================
# Taux et agrégation
# =============================================================================

def test_ajouter_taux():
    df = donnees.ajouter_taux(lignes((100, 80, 20, 8))).iloc[0]

    assert df["taux_regularite"] == pytest.approx(90.0)   # (80 - 8) / 80
    assert df["taux_annulation"] == pytest.approx(20.0)   # 20 / 100
    assert df["taux_retard"] == pytest.approx(8.0)        # 8 / 100


def test_ajouter_taux_sans_train_circule():
    df = donnees.ajouter_taux(lignes((10, 0, 10, 0))).iloc[0]

    assert math.isnan(df["taux_regularite"])


def test_agreger_additionne_les_comptages_au_lieu_de_moyenner_les_taux():
    # Liaison A : 10 trains, 50 % de retards. Liaison B : 1 000 trains, 0 % de retards.
    # Moyenne des taux : 75 % (faux). Total recalculé : 1 000 / 1 010 = 99,5 %.
    df = lignes((10, 10, 0, 5), (1000, 1000, 0, 0), service=["TGV", "TGV"])
    resultat = donnees.agreger(df, ["service"]).iloc[0]

    assert resultat["trains_prevus"] == 1010
    assert resultat["taux_regularite"] == pytest.approx(1005 / 1010 * 100)


def test_total():
    resultat = donnees.total(lignes((100, 90, 10, 9), (100, 100, 0, 1)))

    assert resultat["trains_prevus"] == 200
    assert resultat["taux_regularite"] == pytest.approx(180 / 190 * 100)


def test_total_vide_renvoie_none():
    assert donnees.total(lignes()) is None


def test_lisser_12_mois():
    dates = pd.date_range("2024-01-01", periods=13, freq="MS")
    df = lignes(*[(100, 100, 0, 10)] * 12, (100, 100, 0, 22), date=dates)
    resultat = donnees.lisser_12_mois(df.sample(frac=1, random_state=0))  # ordre mélangé

    assert resultat["date"].is_monotonic_increasing
    assert resultat["taux_regularite"].iloc[:11].isna().all()       # pas assez d'historique
    assert resultat["trains_prevus"].iloc[11] == 1200
    assert resultat["taux_retard"].iloc[11] == pytest.approx(10.0)  # 120 / 1200
    assert resultat["taux_retard"].iloc[12] == pytest.approx(11.0)  # (110 + 22) / 1200


# =============================================================================
# Filtres et indicateurs d'un mois
# =============================================================================

def test_donnees_type_ter_ecarte_les_perimetres_sans_region():
    df = lignes((1, 1, 0, 0), (1, 1, 0, 0), (1, 1, 0, 0),
                type_train=["TER", "TER", "TGV"], region=["Bretagne", None, None], service_tgv=None)

    assert len(donnees.donnees_type(df, "TER")) == 1


def test_donnees_type_tgv_national_uniquement():
    df = lignes((1, 1, 0, 0), (1, 1, 0, 0),
                type_train="TGV", region=None, service_tgv=["National", "International"])

    assert list(donnees.donnees_type(df, "TGV")["service_tgv"]) == ["National"]


def test_indicateurs_mois():
    janvier, fevrier = pd.Timestamp("2025-01-01"), pd.Timestamp("2025-02-01")
    df = lignes((100, 90, 10, 9), (100, 100, 0, 1), (50, 50, 0, 50), date=[janvier, janvier, fevrier])
    resultat = donnees.indicateurs_mois(df, janvier)

    assert resultat["trains_prevus"] == 200
    assert resultat["trains_a_l_heure"] == 180       # 190 circulés - 10 en retard
    assert resultat["taux_retard"] == pytest.approx(5.0)


def test_indicateurs_mois_absent_renvoie_none():
    df = lignes((100, 90, 10, 9), date=[pd.Timestamp("2025-01-01")])

    assert donnees.indicateurs_mois(df, pd.Timestamp("2025-03-01")) is None


def test_repartition_par_entite():
    df = lignes((100, 90, 10, 30), (100, 100, 0, 0), (50, 50, 0, 0),
                region=["Bretagne", "Normandie", "Normandie"])
    resultat = donnees.repartition_par_entite(df, "region")

    assert list(resultat["region"]) == ["Bretagne", "Normandie"]   # la moins à l'heure d'abord
    parts = resultat[["part_a_l_heure", "part_en_retard", "part_annules"]].sum(axis=1)
    assert parts.tolist() == pytest.approx([100.0, 100.0])
    bretagne = resultat.iloc[0]
    assert bretagne["part_a_l_heure"] == pytest.approx(60.0)       # 60 à l'heure sur 100
    assert bretagne["part_annules"] == pytest.approx(10.0)


# =============================================================================
# Retards TGV
# =============================================================================

def retards(*valeurs: tuple) -> pd.DataFrame:
    """(trains en retard, retard moyen, > 15 min, > 30 min, > 60 min) pour janvier 2025."""
    df = pd.DataFrame(valeurs, columns=[
        "trains_en_retard", "retard_moyen_min", "retards_sup_15", "retards_sup_30", "retards_sup_60",
    ])
    return df.assign(date=pd.Timestamp("2025-01-01"))


def test_indicateurs_retards_mois_moyenne_ponderee():
    # 10 retards de 10 min en moyenne, 30 retards de 30 min : moyenne pondérée 25 min (et non 20).
    df = retards((10, 10.0, 2, 1, 0), (30, 30.0, 18, 9, 3))
    resultat = donnees.indicateurs_retards_mois(df, pd.Timestamp("2025-01-01"))

    assert resultat["trains_en_retard"] == 40
    assert resultat["retard_moyen_min"] == pytest.approx(25.0)
    assert resultat["part_sup_30"] == pytest.approx(10 / 40 * 100)


def test_indicateurs_retards_mois_ignore_les_durees_invalides():
    df = retards((10, 10.0, 2, 1, 0), (30, 30.0, None, None, None))
    resultat = donnees.indicateurs_retards_mois(df, pd.Timestamp("2025-01-01"))

    assert resultat["trains_en_retard"] == 40
    assert resultat["part_sup_30"] == pytest.approx(10.0)   # 1 sur les 10 retards au détail valide


def test_indicateurs_retards_mois_absent_renvoie_none():
    assert donnees.indicateurs_retards_mois(retards((10, 10.0, 2, 1, 0)), pd.Timestamp("2024-01-01")) is None


def test_repartition_causes_ponderee_par_les_retards_de_plus_de_15_min():
    causes_a = dict.fromkeys(donnees.CAUSES_RETARD, 0.0) | {"cause_infrastructure": 100.0}
    causes_b = dict.fromkeys(donnees.CAUSES_RETARD, 0.0) | {"cause_externe": 100.0}
    df = pd.DataFrame([{"retards_sup_15": 30, **causes_a}, {"retards_sup_15": 10, **causes_b}])
    parts, nombre = donnees.repartition_causes(df)

    assert nombre == 40
    assert parts["cause_infrastructure"] == pytest.approx(75.0)
    assert parts["cause_externe"] == pytest.approx(25.0)
    assert parts.sum() == pytest.approx(100.0)


def test_repartition_causes_sans_retard_renvoie_none():
    df = pd.DataFrame([{"retards_sup_15": 0, **dict.fromkeys(donnees.CAUSES_RETARD, 0.0)}])

    assert donnees.repartition_causes(df) is None


def test_repartition_durees():
    resultat = donnees.repartition_durees(retards((40, 20.0, 20, 10, 4)))

    assert resultat.to_dict() == {
        "Moins de 15 min": 20, "15 à 30 min": 10, "30 à 60 min": 6, "Plus de 60 min": 4,
    }
    assert resultat.sum() == 40


# =============================================================================
# Configuration et état d'alimentation
# =============================================================================

def test_lire_config(tmp_path, monkeypatch):
    fichier = tmp_path / "config.env"
    fichier.write_text(
        '# commentaire\n'
        'PROCESSED_DIR="data/processed"   # commentaire en fin de ligne\n'
        'DATASETS=(\n  "jeu-1"\n)\n'
        'ALERTE_DECALAGE_MAX_OK=2\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(donnees, "CONFIG_FILE", fichier)
    monkeypatch.setenv("ALERTE_DECALAGE_MAX_OK", "3")   # la variable d'environnement est prioritaire

    config = donnees.lire_config()

    assert config["PROCESSED_DIR"] == "data/processed"
    assert config["ALERTE_DECALAGE_MAX_OK"] == "3"
    assert "DATASETS" not in config


def test_etat_alimentation(tmp_path, monkeypatch):
    fichier = tmp_path / "etat_alimentation.csv"
    pd.DataFrame({
        "type_train": ["TER", "TGV", "Intercités"],
        "premier_mois": ["2013-01-01", "2018-01-01", "2014-01-01"],
        "dernier_mois": ["2026-10-01", "2026-08-01", "2025-06-01"],
        "date_maj_sncf": ["2026-11-28", "2026-09-30", "2025-07-15"],
    }).to_csv(fichier, index=False)
    monkeypatch.setattr(donnees, "FICHIER_ETAT", fichier)
    monkeypatch.setattr(donnees, "CONFIG", {"ALERTE_DECALAGE_MAX_OK": "2", "ALERTE_DECALAGE_MAX_RETARD": "4"})

    etat = donnees.etat_alimentation(pd.Timestamp("2026-12-17"))

    assert etat.loc["TER", "decalage_mois"] == 2
    assert etat.loc["TER", "statut"] == "À jour"
    assert etat.loc["TGV", "statut"] == "En retard"       # 4 mois
    assert etat.loc["Intercités", "statut"] == "Interrompu"


def test_etat_alimentation_fichier_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(donnees, "FICHIER_ETAT", tmp_path / "absent.csv")

    assert donnees.etat_alimentation() is None


# =============================================================================
# Carte : classes de fiabilité et d'évolution
# =============================================================================

@pytest.mark.parametrize("valeur, attendu", [
    (50.0, "Très mauvaise"), (70.0, "Mauvaise"), (79.9, "Mauvaise"),
    (80.0, "Moyenne"), (88.0, "Bonne"), (99.0, "Très bonne"), (float("nan"), None),
])
def test_categorie(valeur, attendu):
    assert carte.categorie(valeur, [70.0, 80.0, 85.0, 90.0]) == attendu


@pytest.mark.parametrize("ecart, attendu", [
    (-8.0, "Forte dégradation"), (-5.0, "Forte dégradation"), (-2.0, "Dégradation"),
    (0.0, "Stable"), (0.9, "Stable"), (1.0, "Amélioration"), (5.0, "Forte amélioration"),
    (float("nan"), None),
])
def test_classe_evolution(ecart, attendu, monkeypatch):
    monkeypatch.setattr(carte, "EVOLUTION_STABLE", 1.0)
    monkeypatch.setattr(carte, "EVOLUTION_FORTE", 5.0)

    assert carte.classe_evolution(ecart) == attendu


def test_seuils_fiabilite():
    df = pd.DataFrame({
        "categorie_fiabilite": ["Très mauvaise", "Mauvaise", "Mauvaise", "Moyenne", "Bonne", "Très bonne"],
        "taux_sans_probleme": [40.0, 72.0, 70.0, 80.0, 86.0, 93.0],
    })

    assert carte.seuils_fiabilite(df) == [70.0, 80.0, 86.0, 93.0]


# =============================================================================
# Formatage à la française
# =============================================================================

def test_pct():
    assert composants.pct(89.456) == "89,5 %"


def test_entier():
    assert composants.entier(1234567) == "1 234 567"


def test_mois_et_date_fr():
    assert composants.mois_fr(pd.Timestamp("2026-02-01")) == "févr. 2026"
    assert composants.date_fr(pd.Timestamp("2026-08-15")) == "15 août 2026"
