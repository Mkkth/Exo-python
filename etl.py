"""Importe les règles RG Markdown dans le référentiel d'actions JSON."""

import argparse
import json
import logging
import re
import sys
from pathlib import Path
from typing import Any

# Chemins utilisés lorsque l'utilisateur ne fournit aucun argument au CLI.
DOSSIER_RG_PAR_DEFAUT = Path(__file__).parent / "ETL" / "RG"
FICHIER_JSON_PAR_DEFAUT = Path(__file__).parent / "ETL" / "referentiel_actions_sugeste.json"

# Le titre Markdown fournit l'identifiant RG et son libellé.
REGEX_TITRE = re.compile(r"^##\s+-?\s*(RG-?\d+)\s*:\s*(.*?)\s*$", re.IGNORECASE)
# Normalise les identifiants avec ou sans tiret (RG01 ou RG-01).
REGEX_PROPRIETE = re.compile(r"^\s*-\s+\*\*(.+?)\*\*\s*:\s*(.*?)\s*$")


def extraire_action(chemin_markdown: Path, champs_action: list[str]) -> dict[str, str]:
    """Extrait l'identifiant, le titre et les propriétés d'un fichier RG."""
    # liste les valeurs avant la lecture afin d'avoir une structure propre.
    identifiant: str | None = None
    titre = ""
    proprietes: dict[str, str] = {}
    # Initialise les valeurs avant la lecture pour garantir une structure complète.

    # Lit le fichier Markdown et parcourt ses lignes une à une.
    contenu = chemin_markdown.read_text(encoding="utf-8")
    for ligne in contenu.splitlines():
        # Recherche d'abord le titre contenant l'identifiant RG.
        correspondance_titre = REGEX_TITRE.match(ligne)
        if correspondance_titre:
            if identifiant is not None:
                raise ValueError(f"Plusieurs titres RG trouvés dans {chemin_markdown}")
            identifiant, titre = correspondance_titre.groups()
            identifiant = identifiant.upper()
            if identifiant.startswith("RG") and not identifiant.startswith("RG-"):
                identifiant = identifiant.replace("RG", "RG-", 1)
            continue

        # Recherche ensuite les propriétés de l'action prises en charge par le modèle JSON.
        correspondance_propriete = REGEX_PROPRIETE.match(ligne)
        if correspondance_propriete:
            nom_propriete, valeur = correspondance_propriete.groups()
            if nom_propriete in champs_action:
                proprietes[nom_propriete] = valeur.strip()

    if identifiant is None:
        raise ValueError(f"Aucun titre de la forme '## RG-xx : ...' trouvé dans {chemin_markdown}")

    # Génère une action complète en gardant les colonnes du modèle.
    action = {champ: "" for champ in champs_action}
    action["id"] = identifiant
    if "titre" in action:
        action["titre"] = titre.strip()
    if "nom_action" in action:
        action["nom_action"] = titre.strip()
    action.update(proprietes)
    return action


def importer_actions(dossier_rg: Path, fichier_json: Path) -> list[dict[str, Any]]:
    """Ajoute ou actualise les actions provenant des fichiers Markdown."""
    # Vérifie les chemins d'entrée avant de charger ou modifier les données.
    if not dossier_rg.is_dir():
        raise FileNotFoundError(f"Le dossier RG est introuvable : {dossier_rg}")
    if not fichier_json.is_file():
        raise FileNotFoundError(f"Le fichier JSON est introuvable : {fichier_json}")

    # Charge le fichier JSON et contrôle son format.
    document = json.loads(fichier_json.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("Le fichier JSON doit contenir un objet à sa racine.")

    actions = document.get("actions")

    # Le référentiel peut contenir les actions à la racine ou dans modules[].actions.
    actions_existantes = actions if isinstance(actions, list) and actions else None
    if actions_existantes is None:
        modules = document.get("modules")
        if not isinstance(modules, list) or not modules:
            raise ValueError("Le fichier JSON doit contenir une liste 'actions' ou 'modules'.")
        premier_module = modules[0]
        if not isinstance(premier_module, dict):
            raise ValueError("Le premier module du JSON doit être un objet.")
        actions_existantes = premier_module.get("actions")
        if not isinstance(actions_existantes, list) or not actions_existantes:
            raise ValueError("Le premier module doit contenir au moins une action servant de modèle.")

    for position, action in enumerate(actions_existantes):
        if not isinstance(action, dict):
            raise ValueError(f"L'action à la position {position} n'est pas un objet JSON.")

    champs_action = list(actions_existantes[0])
    if "id" not in champs_action:
        raise ValueError("Le modèle d'action doit contenir la propriété 'id'.")
    if not {"titre", "nom_action"}.intersection(champs_action):
        raise ValueError("Le modèle d'action doit contenir 'titre' ou 'nom_action'.")

    # Une action vide sert de modèle dans certains référentiels : elle ne doit pas être exportée.
    actions_existantes[:] = [
        action for action in actions_existantes
        if isinstance(action, dict) and isinstance(action.get("id"), str) and action.get("id", "")
    ]

    index_existants: dict[str, int] = {}
    for position, action in enumerate(actions_existantes):
        # Conserve la position de chaque identifiant pour remplacer ou ajouter les actions rapidement.
        identifiant = action.get("id")
        if isinstance(identifiant, str) and identifiant:
            if identifiant in index_existants:
                raise ValueError(f"L'identifiant {identifiant} apparaît plusieurs fois dans le JSON.")
            index_existants[identifiant] = position

    # Trie les fichiers pour obtenir un résultat déterministe.
    # Chaque fichier produit une action qui sera ajoutée ou remplacée.
    extraites: list[dict[str, Any]] = []
    for chemin_markdown in sorted(dossier_rg.glob("*.md")):
        extraites.append(extraire_action(chemin_markdown, champs_action))

    # La mise à jour conserve les actions existantes absentes du dossier RG.
    for action in extraites:
        identifiant = action["id"]
        if identifiant in index_existants:
            actions_existantes[index_existants[identifiant]] = action
        else:
            index_existants[identifiant] = len(actions_existantes)
            actions_existantes.append(action)

    # Le document racine reste inchangé ; seule la liste des actions est mise à jour.
    if isinstance(document.get("actions"), list):
        document["actions"] = actions_existantes
    else:
        modules = document["modules"]
        modules[0]["actions"] = actions_existantes

    charger_actions(actions_existantes, fichier_json)
    return actions_existantes


def charger_actions(actions: list[dict[str, Any]], fichier_json: Path) -> None:
    """Écrit la liste d'actions mise à jour dans le fichier JSON."""
    if not fichier_json.is_file():
        raise FileNotFoundError(f"Le fichier JSON est introuvable : {fichier_json}")

    document = json.loads(fichier_json.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("Le fichier JSON doit contenir un objet à sa racine.")

    if isinstance(document.get("actions"), list):
        document["actions"] = actions
    else:
        modules = document.get("modules")
        if not isinstance(modules, list) or not modules:
            raise ValueError("Le fichier JSON doit contenir 'actions' ou 'modules'.")
        modules[0]["actions"] = actions

    fichier_json.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    # Force l'encodage UTF-8 pour afficher correctement les caractères français.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    # Configure un affichage simple des informations et des erreurs dans le terminal.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    parser = argparse.ArgumentParser(description="Importe les règles RG Markdown dans le référentiel JSON.")
    # Les arguments permettent de traiter un autre dossier RG ou référentiel JSON.
    parser.add_argument("--rg", type=Path, default=DOSSIER_RG_PAR_DEFAUT)
    parser.add_argument("--json", type=Path, default=FICHIER_JSON_PAR_DEFAUT)
    arguments = parser.parse_args()

    try:
        # Journalise les étapes principales sans afficher chaque ligne du fichier Markdown.
        logging.info("Début du processus ETL")
        actions = importer_actions(arguments.rg, arguments.json)
        logging.info("%d action(s) chargée(s) dans %s", len(actions), arguments.json)
        print(json.dumps(actions, ensure_ascii=False, indent=2))
    except Exception:
        logging.exception("Échec du processus ETL")
        raise SystemExit(1)


if __name__ == "__main__":
    main()