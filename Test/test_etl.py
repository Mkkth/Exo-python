import json
import tempfile
import unittest
from pathlib import Path
 
from ETL.etl import extraire_action, importer_actions, normaliser_identifiant
 
 
class NormaliserIdentifiantTests(unittest.TestCase):
    def test_rend_rg01_et_rg_01_de_la_meme_facon(self):
        self.assertEqual(normaliser_identifiant("RG01"), "RG-01")
        self.assertEqual(normaliser_identifiant("RG-01"), "RG-01")
 
 
    def test_ne_change_pas_un_identifiant_inconnu(self):
        self.assertEqual(normaliser_identifiant("AUTRE"), "AUTRE")
 
 
class ExtraireActionTests(unittest.TestCase):
    def test_extrait_l_action_et_ses_proprietes(self):
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / "RG_01.md"
            fichier.write_text(
                "## RG01 : Afficher l'historique\n"
                "- **Acteur / Droit requis** : Tous les profils.\n"
                "- **Prérequis** : Être connecté\n"
                "- **Action système** : Afficher la page.\n",
                encoding="utf-8",
            )
 
            action = extraire_action(
                fichier,
                [
                    "id",
                    "titre",
                    "profils_autorises",
                    "prerequis",
                    "actions_resultat",
                ],
            )
 
        self.assertEqual(action["id"], "RG-01")
        self.assertEqual(action["titre"], "Afficher l'historique")
        self.assertEqual(action["profils_autorises"], "Tous les profils.")
        self.assertEqual(action["prerequis"], "Être connecté")
        self.assertEqual(action["actions_resultat"], "Afficher la page.")
 
    def test_refuse_un_fichier_sans_titre_rg(self):
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / "sans_titre.md"
            fichier.write_text("Texte sans titre RG.", encoding="utf-8")
 
            with self.assertRaises(ValueError):
                extraire_action(fichier, ["id", "titre"])
 
 
class ImporterActionsTests(unittest.TestCase):
    def test_remplace_une_action_existante_et_en_ajoute_une_nouvelle(self):
        with tempfile.TemporaryDirectory() as dossier:
            dossier_temp = Path(dossier)
            dossier_rg = dossier_temp / "RG"
            dossier_rg.mkdir()
 
            (dossier_rg / "RG01.md").write_text(
                "## RG-01 : Nouvelle description\n"
                "- **Prérequis** : Nouvelle condition\n",
                encoding="utf-8",
            )
            (dossier_rg / "RG03.md").write_text(
                "## RG-03 : Troisième action\n",
                encoding="utf-8",
            )
 
            fichier_json = dossier_temp / "actions.json"
            fichier_json.write_text(
                json.dumps(
                    {
                        "actions": [
                            {
                                "id": "RG01",
                                "titre": "Ancienne description",
                                "prerequis": "Ancienne condition",
                            },
                            {
                                "id": "RG-02",
                                "titre": "Deuxième action",
                                "prerequis": "",
                            },
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
 
            actions = importer_actions(dossier_rg, fichier_json)
 
            resultat_json = json.loads(
                fichier_json.read_text(encoding="utf-8")
            )
 
        self.assertEqual([action["id"] for action in actions], ["RG-01", "RG-02", "RG-03"])
        self.assertEqual(actions[0]["titre"], "Nouvelle description")
        self.assertEqual(actions[0]["prerequis"], "Nouvelle condition")
        self.assertEqual(actions[2]["titre"], "Troisième action")
        self.assertEqual(resultat_json["actions"], actions)
 
    def test_met_a_jour_les_actions_du_premier_module(self):
        with tempfile.TemporaryDirectory() as dossier:
            dossier_temp = Path(dossier)
            dossier_rg = dossier_temp / "RG"
            dossier_rg.mkdir()
            (dossier_rg / "RG01.md").write_text(
                "## RG-01 : Action mise à jour\n",
                encoding="utf-8",
            )

            action_modele = {"id": "RG-01", "nom_action": "Ancienne action"}
            fichier_json = dossier_temp / "actions.json"
            fichier_json.write_text(
                json.dumps(
                    {
                        "actions": [],
                        "modules": [{"actions": [action_modele]}],
                    }
                ),
                encoding="utf-8",
            )

            actions = importer_actions(dossier_rg, fichier_json)
            resultat_json = json.loads(fichier_json.read_text(encoding="utf-8"))

        self.assertEqual(actions[0]["nom_action"], "Action mise à jour")
        self.assertEqual(resultat_json["actions"], [])
        self.assertEqual(resultat_json["modules"][0]["actions"], actions)

 
if __name__ == "__main__":
    unittest.main()
 
 