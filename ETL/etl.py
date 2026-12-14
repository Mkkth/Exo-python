"""Importe les règles RG .md dans le référentiel d'actions JSON."""

import argparse
import json
import logging
import re
import sys
from pathlib import Path
from typing import Any

# Chemins utilisés lorsque l'utilisateur ne fournit aucun argument au CLI.
DOSSIER_RG_PAR_DEFAUT = Path(__file__).parent.parent / "SRC"
FICHIER_JSON_PAR_DEFAUT = Path(__file__).parent.parent / "SRC" / "referentiel_actions_sugeste.json"

# Le titre Markdown fournit l'identifiant RG et son libellé.
REGEX_TITRE = re.compile(r"^##\s+-?\s*(RG-?\d+)\s*:\s*(.*?)\s*$", re.IGNORECASE)
# Repère les propriétés Markdown écrites sous la forme « **Nom** : valeur ».
REGEX_PROPRIETE = re.compile(r"^\s*-\s+\*\*(.+?)\*\*\s*:\s*(.*?)\s*$")

# Accepte les variantes de libellés Markdown et les associe aux clés du JSON.
CORRESPONDANCE_PROPRIETES = {
    "acteur / droit requis": "profils_autorises",
    "acteur/droit requis": "profils_autorises",
    "acteurs / droits requis": "profils_autorises",
    "acteurs/droits requis": "profils_autorises",
    "profil autorisé": "profils_autorises",
    "profils autorisés": "profils_autorises",
    "prérequis": "prerequis",
    "condition": "prerequis",
    "déclencheur": "declencheur",
    "règle métier": "regles_metier",
    "regle métier": "regles_metier",
    "action système": "actions_resultat",
    "action systeme": "actions_resultat",
    "écran suivant": "liaison_figma",
    "ecran suivant": "liaison_figma",
    "flux uml": "flux_uml",
}


def normaliser_identifiant(valeur: str) -> str:
    """Uniformise RG01 et RG-01 sous la forme RG-01."""
    identifiant = valeur.strip().upper()
    correspondance = re.fullmatch(r"RG-?(\d+)", identifiant)
    if correspondance:
        return f"RG-{correspondance.group(1)}"
    return identifiant


def extraire_action(chemin_markdown: Path, champs_action: list[str]) -> dict[str, str]:
    """Extrait l'identifiant, le titre et les propriétés d'un fichier RG."""
    identifiant: str | None = None
    titre = ""
    proprietes: dict[str, str] = {}

    contenu = chemin_markdown.read_text(encoding="utf-8")
    for ligne in contenu.splitlines():
        correspondance_titre = REGEX_TITRE.match(ligne)
        if correspondance_titre:
            if identifiant is not None:
                raise ValueError(f"Plusieurs titres RG trouvés dans {chemin_markdown}")
            identifiant, titre = correspondance_titre.groups()
            identifiant = normaliser_identifiant(identifiant)
            continue

        correspondance_propriete = REGEX_PROPRIETE.match(ligne)
        if correspondance_propriete:
            nom_propriete, valeur = correspondance_propriete.groups()
            cle_normalisee = re.sub(r"\s+", " ", nom_propriete.strip().lower())
            nom_json = CORRESPONDANCE_PROPRIETES.get(cle_normalisee)
            if nom_json in champs_action:
                proprietes[nom_json] = valeur.strip()

    if identifiant is None:
        raise ValueError(f"Aucun titre de la forme '## RG-xx : ...' trouvé dans {chemin_markdown}")

    action = {champ: "" for champ in champs_action}
    action["id"] = identifiant
    if "titre" in action:
        action["titre"] = titre.strip()
    if "nom_action" in action:
        action["nom_action"] = titre.strip()
    action.update(proprietes)
    return action


def _obtenir_actions_et_conteneur(
    document: dict[str, Any],
) -> tuple[list[Any], dict[str, Any]]:
    """Retourne les actions modèles et le conteneur à mettre à jour."""
    actions = document.get("actions")
    if isinstance(actions, list) and actions:
        return actions, document

    modules = document.get("modules")
    if not isinstance(modules, list) or not modules:
        raise ValueError("Le fichier JSON doit contenir une liste 'actions' ou 'modules'.")

    premier_module = modules[0]
    if not isinstance(premier_module, dict):
        raise ValueError("Le premier module du JSON doit être un objet.")

    actions = premier_module.get("actions")
    if not isinstance(actions, list) or not actions:
        raise ValueError("Le premier module doit contenir au moins une action servant de modèle.")
    return actions, premier_module


def _valider_modele_action(actions: list[Any]) -> list[str]:
    """Valide les actions existantes et retourne les champs du modèle."""
    for position, action in enumerate(actions):
        if not isinstance(action, dict):
            raise ValueError(f"L'action à la position {position} n'est pas un objet JSON.")

    champs_action = list(actions[0])
    if "id" not in champs_action:
        raise ValueError("Le modèle d'action doit contenir la propriété 'id'.")
    if not {"titre", "nom_action"}.intersection(champs_action):
        raise ValueError("Le modèle d'action doit contenir 'titre' ou 'nom_action'.")
    return champs_action


def _indexer_actions(actions: list[Any]) -> dict[str, int]:
    """Écarte le gabarit et indexe les actions existantes par identifiant."""
    actions[:] = [
        action
        for action in actions
        if isinstance(action, dict) and isinstance(action.get("id"), str) and action.get("id", "")
    ]

    index: dict[str, int] = {}
    for position, action in enumerate(actions):
        identifiant = normaliser_identifiant(action["id"])
        if identifiant in index:
            raise ValueError(f"L'identifiant {action['id']} apparaît plusieurs fois dans le JSON.")
        action["id"] = identifiant
        index[identifiant] = position
    return index


def importer_actions(dossier_rg: Path, fichier_json: Path) -> list[dict[str, Any]]:
    """Ajoute ou actualise les actions provenant des fichiers Markdown."""
    if not dossier_rg.is_dir():
        raise FileNotFoundError(f"Le dossier RG est introuvable : {dossier_rg}")
    if not fichier_json.is_file():
        raise FileNotFoundError(f"Le fichier JSON est introuvable : {fichier_json}")

    document = json.loads(fichier_json.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("Le fichier JSON doit contenir un objet à sa racine.")

    actions_existantes, conteneur_actions = _obtenir_actions_et_conteneur(document)
    champs_action = _valider_modele_action(actions_existantes)
    index_existants = _indexer_actions(actions_existantes)

    chemins_markdown = sorted(dossier_rg.glob("*.md"))
    for chemin_markdown in chemins_markdown:
        action = extraire_action(chemin_markdown, champs_action)
        identifiant = action["id"]
        if identifiant in index_existants:
            actions_existantes[index_existants[identifiant]] = action
        else:
            index_existants[identifiant] = len(actions_existantes)
            actions_existantes.append(action)

    conteneur_actions["actions"] = actions_existantes

    fichier_json.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return actions_existantes


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    parser = argparse.ArgumentParser(description="Importe les règles RG Markdown dans le référentiel JSON.")
    parser.add_argument("--rg", type=Path, default=DOSSIER_RG_PAR_DEFAUT)
    parser.add_argument("--json", type=Path, default=FICHIER_JSON_PAR_DEFAUT)
    arguments = parser.parse_args()

    try:
        logging.info("Début du processus ETL")
        actions = importer_actions(arguments.rg, arguments.json)
        logging.info("%d action(s) chargée(s) dans %s", len(actions), arguments.json)
        print(json.dumps(actions, ensure_ascii=False, indent=2))
    except Exception:
        logging.exception("Échec du processus ETL")
        raise SystemExit(1)


if __name__ == "__main__":
    main()