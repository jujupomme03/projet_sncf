"""
test_preprocess.py — Tests unitaires de src/preprocess.py (étape 2 du pipeline).

Chaque test donne à UNE fonction un petit DataFrame écrit à la main, dont on
connaît le résultat attendu : ni API, ni fichier de data/, ni réseau.
Lancement : python -m pytest
"""

import json
import math

import pandas as pd
import pytest

import preprocess as pp


# =============================================================================
# Outils
# =============================================================================

def ligne_commune(**valeurs) -> dict:
    """Une ligne au format commun (après format_*), avec des valeurs par défaut valides."""
    ligne = {
        "date": "2025-01", "type_train": "TGV", "perimetre": "PARIS → LYON", "region": None,
        "gare_depart": "PARIS", "gare_arrivee": "LYON", "service_tgv": "National",
        "trains_prevus": 100, "trains_circules": 95, "trains_annules": 5, "trains_en_retard": 10,
    }
    ligne.update(valeurs)
    return ligne


def table_finale(**modifs) -> pd.DataFrame:
    """Une petite table de sortie valide (3 types de train) pour tester verifier()."""
    lignes = [
        ligne_commune(type_train="TER", perimetre="Bretagne", region="Bretagne",
                      gare_depart=None, gare_arrivee=None, service_tgv=None),
        ligne_commune(type_train="Intercités", service_tgv=None),
        ligne_commune(),
    ]
    df = pp.calculer_indicateurs(pd.DataFrame(lignes))
    for colonne, valeur in modifs.items():
        df.loc[0, colonne] = valeur
    return df


# =============================================================================
# 2. Mise au format commun
# =============================================================================

class TestFormatTer:
    def brut(self, lignes: list[tuple]) -> pd.DataFrame:
        return pd.DataFrame(lignes, columns=[
            "date", "region", "nombre_de_trains_programmes", "nombre_de_trains_ayant_circule",
            "nombre_de_trains_annules", "nombre_de_trains_en_retard_a_l_arrivee",
        ])

    def test_anciennes_regions_additionnees_dans_la_region_actuelle(self):
        brut = self.brut([
            ("2015-01", "Alsace", 100, 90, 10, 5),
            ("2015-01", "Lorraine", 200, 180, 20, 15),
            ("2015-01", "Bretagne", 50, 50, 0, 1),
        ])
        df = pp.format_ter(brut).set_index("perimetre")

        assert set(df.index) == {"Grand Est", "Bretagne"}
        assert df.loc["Grand Est", "trains_prevus"] == 300
        assert df.loc["Grand Est", "trains_en_retard"] == 20
        assert df.loc["Grand Est", "region"] == "Grand Est"
        assert (df["type_train"] == "TER").all()

    def test_lot_ouvert_a_la_concurrence_rattache_a_sa_region(self):
        brut = self.brut([
            ("2025-01", "Hauts-de-France", 1000, 950, 50, 100),
            ("2025-01", "Etoile Amiens", 100, 90, 10, 5),
        ])
        df = pp.format_ter(brut)

        assert len(df) == 1
        assert df.loc[0, "perimetre"] == "Hauts-de-France"
        assert df.loc[0, "trains_prevus"] == 1100

    def test_un_comptage_manquant_rend_le_total_de_la_region_vide(self):
        brut = self.brut([
            ("2013-01", "Alsace", 100, 90, 10, 5),
            ("2013-01", "Lorraine", None, None, None, None),
        ])
        df = pp.format_ter(brut)

        assert df[pp.COMPTAGES].isna().all(axis=None)

    def test_region_inconnue_garde_son_nom_sans_region(self):
        df = pp.format_ter(self.brut([("2025-01", "Atlantide", 10, 10, 0, 0)]))

        assert df.loc[0, "perimetre"] == "Atlantide"
        assert pd.isna(df.loc[0, "region"])


def test_format_intercites_construit_la_liaison():
    brut = pd.DataFrame([{
        "date": "2025-01", "depart": "PARIS", "arrivee": "TOULOUSE",
        "nombre_de_trains_programmes": 60, "nombre_de_trains_ayant_circule": 58,
        "nombre_de_trains_annules": 2, "nombre_de_trains_en_retard_a_l_arrivee": 7,
    }])
    df = pp.format_intercites(brut)

    assert df.loc[0, "perimetre"] == "PARIS → TOULOUSE"
    assert df.loc[0, "type_train"] == "Intercités"
    assert df.loc[0, "trains_circules"] == 58


def test_format_tgv_calcule_les_trains_ayant_circule():
    brut = pd.DataFrame([{
        "date": "2025-01", "service": "National", "gare_depart": "PARIS", "gare_arrivee": "LYON",
        "nb_train_prevu": 300, "nb_annulation": 12, "nb_train_retard_arrivee": 40,
    }])
    df = pp.format_tgv(brut)

    assert df.loc[0, "trains_circules"] == 288   # 300 prévus - 12 annulés
    assert df.loc[0, "service_tgv"] == "National"


# =============================================================================
# 3. Nettoyage
# =============================================================================

class TestNettoyer:
    def nettoyer(self, lignes: list[dict]) -> pd.DataFrame:
        return pp.nettoyer(pd.DataFrame(lignes), "TGV")

    def test_ligne_valide_conservee_et_date_convertie(self):
        df = self.nettoyer([ligne_commune()])

        assert len(df) == 1
        assert df.loc[0, "date"] == pd.Timestamp("2025-01-01")
        assert df["trains_prevus"].dtype == "int64"

    @pytest.mark.parametrize("probleme", [
        {"date": "janvier 2025"},                              # date illisible
        {"trains_en_retard": None},                            # comptage manquant
        {"trains_prevus": 0, "trains_circules": 0,
         "trains_annules": 0, "trains_en_retard": 0},          # aucun train prévu
        {"trains_annules": -1},                                # comptage négatif
        {"trains_circules": 120},                              # plus de circulés que de prévus
        {"trains_annules": 150},                               # plus d'annulés que de prévus
        {"trains_en_retard": 96},                              # plus de retards que de circulés
    ])
    def test_ligne_invalide_retiree(self, probleme):
        df = self.nettoyer([ligne_commune(), ligne_commune(perimetre="PARIS → NICE", **probleme)])

        assert list(df["perimetre"]) == ["PARIS → LYON"]

    def test_doublons_additionnes(self):
        df = self.nettoyer([ligne_commune(), ligne_commune()])

        assert len(df) == 1
        assert df.loc[0, "trains_prevus"] == 200
        assert df.loc[0, "trains_en_retard"] == 20


class TestGarderFrance:
    def test_ter_inchange(self):
        df = pd.DataFrame([ligne_commune(type_train="TER", gare_depart="GENEVE")])

        assert len(pp.garder_france(df, "TER")) == 1

    def test_tgv_international_ou_gare_etrangere_retire(self):
        df = pd.DataFrame([
            ligne_commune(),
            ligne_commune(service_tgv="International"),
            ligne_commune(gare_arrivee="BARCELONA"),    # classé « National » par la source
        ])
        resultat = pp.garder_france(df, "TGV")

        assert len(resultat) == 1
        assert resultat.iloc[0]["gare_arrivee"] == "LYON"

    def test_intercites_gare_etrangere_retiree(self):
        df = pd.DataFrame([
            ligne_commune(service_tgv=None),
            ligne_commune(service_tgv=None, gare_depart="GENEVE"),
        ])

        assert len(pp.garder_france(df, "Intercités")) == 1


# =============================================================================
# 4. Indicateurs
# =============================================================================

class TestCalculerIndicateurs:
    def test_taux(self):
        df = pp.calculer_indicateurs(pd.DataFrame([ligne_commune()])).iloc[0]

        assert df["trains_a_l_heure"] == 85                   # 95 circulés - 10 en retard
        assert df["taux_regularite"] == pytest.approx(89.47)  # 85 / 95, arrondi à 2 décimales
        assert df["taux_annulation"] == pytest.approx(5.0)    # 5 / 100
        assert df["taux_sans_probleme"] == pytest.approx(85.0)  # 85 / 100

    def test_aucun_train_circule_regularite_vide(self):
        ligne = ligne_commune(trains_circules=0, trains_annules=100, trains_en_retard=0)
        df = pp.calculer_indicateurs(pd.DataFrame([ligne])).iloc[0]

        assert math.isnan(df["taux_regularite"])
        assert df["taux_annulation"] == pytest.approx(100.0)


@pytest.mark.parametrize("date, nom_mois, saison", [
    ("2025-12-01", "Décembre", "Hiver"),
    ("2025-01-01", "Janvier", "Hiver"),
    ("2025-03-01", "Mars", "Printemps"),
    ("2025-08-01", "Août", "Été"),
    ("2025-11-01", "Novembre", "Automne"),
])
def test_ajouter_variables_temps(date, nom_mois, saison):
    df = pp.ajouter_variables_temps(pd.DataFrame({"date": [pd.Timestamp(date)]})).iloc[0]

    assert df["annee"] == 2025
    assert df["mois"] == pd.Timestamp(date).month
    assert df["nom_mois"] == nom_mois
    assert df["saison"] == saison


class TestCategorieFiabilite:
    def test_extremes_classes_aux_extremes(self):
        df = pd.DataFrame({"type_train": "TGV", "taux_sans_probleme": range(50, 100)})
        categories = pp.ajouter_categorie_fiabilite(df)["categorie_fiabilite"]

        assert categories.iloc[0] == "Très mauvaise"
        assert categories.iloc[-1] == "Très bonne"
        assert set(categories) == set(pp.CATEGORIES_FIABILITE)

    def test_seuils_calcules_par_type_de_train(self):
        # Le meilleur mois TER (70 %) est moins bon que le pire TGV (80 %), mais
        # il reste « Très bonne » : chaque type n'est comparé qu'à lui-même.
        df = pd.DataFrame({
            "type_train": ["TER"] * 20 + ["TGV"] * 20,
            "taux_sans_probleme": [50 + i for i in range(20)] + [80 + i for i in range(20)],
        })
        resultat = pp.ajouter_categorie_fiabilite(df)

        assert resultat.loc[19, "categorie_fiabilite"] == "Très bonne"     # TER à 69 %
        assert resultat.loc[20, "categorie_fiabilite"] == "Très mauvaise"  # TGV à 80 %


# =============================================================================
# Retards TGV
# =============================================================================

class TestPreparerRetardsTgv:
    def brut(self, **modifs) -> dict:
        ligne = {
            "date": "2025-01", "service": "National", "gare_depart": "PARIS", "gare_arrivee": "LYON",
            "nb_train_retard_arrivee": 40, "nb_train_retard_sup_15": 20,
            "nb_train_retard_sup_30": 10, "nb_train_retard_sup_60": 4, "retard_moyen_arrivee": 18.5,
            **{cause: 100 / 6 for cause in pp.CAUSES_TGV},
        }
        ligne.update(modifs)
        return ligne

    def test_ligne_valide_renommee(self):
        df = pp.preparer_retards_tgv(pd.DataFrame([self.brut()])).iloc[0]

        assert df["trains_en_retard"] == 40
        assert df["retards_sup_60"] == 4
        assert df["retard_moyen_min"] == 18.5
        assert df["date"] == pd.Timestamp("2025-01-01")

    def test_international_et_sans_retard_retires(self):
        brut = pd.DataFrame([
            self.brut(),
            self.brut(service="International"),
            self.brut(gare_arrivee="MADRID"),
            self.brut(gare_arrivee="NICE", nb_train_retard_arrivee=0),
        ])

        assert len(pp.preparer_retards_tgv(brut)) == 1

    def test_durees_incoherentes_videes_mais_ligne_gardee(self):
        brut = pd.DataFrame([self.brut(nb_train_retard_sup_60=15)])  # plus de > 60 min que de > 30 min
        df = pp.preparer_retards_tgv(brut).iloc[0]

        assert df[["retards_sup_15", "retards_sup_30", "retards_sup_60"]].isna().all()
        assert df["trains_en_retard"] == 40
        assert df["retard_moyen_min"] == 18.5

    def test_causes_toutes_a_zero_videes(self):
        brut = pd.DataFrame([self.brut(**{cause: 0 for cause in pp.CAUSES_TGV})])
        df = pp.preparer_retards_tgv(brut).iloc[0]

        assert df[list(pp.CAUSES_TGV.values())].isna().all()
        assert df["retards_sup_15"] == 20


# =============================================================================
# Métadonnées
# =============================================================================

class TestLireDateMajSncf:
    @pytest.fixture(autouse=True)
    def dossier_metadata(self, tmp_path, monkeypatch):
        monkeypatch.setattr(pp, "METADATA_DIR", tmp_path)
        return tmp_path

    def test_date_lue(self, dossier_metadata):
        contenu = {"metas": {"default": {"modified": "2026-12-01T08:30:00+00:00"}}}
        (dossier_metadata / "jeu.json").write_text(json.dumps(contenu), encoding="utf-8")

        assert pp.lire_date_maj_sncf("jeu.json") == pd.Timestamp("2026-12-01T08:30:00+00:00")

    @pytest.mark.parametrize("contenu", [None, "pas du json", '{"metas": {}}', "[]"])
    def test_absente_ou_illisible_renvoie_none(self, dossier_metadata, contenu):
        if contenu is not None:
            (dossier_metadata / "jeu.json").write_text(contenu, encoding="utf-8")

        assert pp.lire_date_maj_sncf("jeu.json") is None


# =============================================================================
# 5. Contrôles finaux
# =============================================================================

class TestVerifier:
    def test_table_valide_acceptee(self):
        pp.verifier(table_finale())   # ne lève pas d'erreur

    def test_table_vide_refusee(self):
        with pytest.raises(pp.ErreurPretraitement, match="aucune ligne"):
            pp.verifier(table_finale().iloc[0:0])

    def test_doublon_refuse(self):
        df = table_finale()
        with pytest.raises(pp.ErreurPretraitement, match="doublon"):
            pp.verifier(pd.concat([df, df.iloc[[2]]]))

    def test_taux_hors_bornes_refuse(self):
        with pytest.raises(pp.ErreurPretraitement, match="taux_annulation hors de"):
            pp.verifier(table_finale(taux_annulation=120.0))

    def test_type_de_train_absent_refuse(self):
        df = table_finale()
        with pytest.raises(pp.ErreurPretraitement, match="absent.*Intercités"):
            pp.verifier(df[df["type_train"] != "Intercités"])

    def test_gare_etrangere_refusee(self):
        df = table_finale()
        df.loc[2, "gare_arrivee"] = "ZURICH"
        with pytest.raises(pp.ErreurPretraitement, match="ZURICH"):
            pp.verifier(df)
