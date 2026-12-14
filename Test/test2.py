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
    # Les valeurs par défaut permettent de construire une action complète même
    # si certaines propriétés sont absentes du Markdown.
    identifiant: str | None = None
    titre = ""
    proprietes: dict[str, str] = {}

    contenu = chemin_markdown.read_text(encoding="utf-8")
    for ligne in contenu.splitlines():
        # Le titre identifie l'action et fournit son libellé.
        correspondance_titre = REGEX_TITRE.match(ligne)
        if correspondance_titre:
            if identifiant is not None:
                raise ValueError(f"Plusieurs titres RG trouvés dans {chemin_markdown}")
            identifiant, titre = correspondance_titre.groups()
            identifiant = normaliser_identifiant(identifiant)
            continue

        # Les noms des propriétés Markdown sont ramenés à une forme stable
        # avant leur recherche dans la table de correspondance.
        correspondance_propriete = REGEX_PROPRIETE.match(ligne)
        if correspondance_propriete:
            nom_propriete, valeur = correspondance_propriete.groups()
            cle_normalisee = re.sub(r"\s+", " ", nom_propriete.strip().lower())
            nom_json = CORRESPONDANCE_PROPRIETES.get(cle_normalisee)
            if nom_json in champs_action:
                proprietes[nom_json] = valeur.strip()

    if identifiant is None:
        raise ValueError(f"Aucun titre de la forme '## RG-xx : ...' trouvé dans {chemin_markdown}")

    # Reprend les clés du modèle JSON pour ne pas modifier la structure attendue.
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
    # Valide les deux sources avant de commencer l'import.
    if not dossier_rg.is_dir():
        raise FileNotFoundError(f"Le dossier RG est introuvable : {dossier_rg}")
    if not fichier_json.is_file():
        raise FileNotFoundError(f"Le fichier JSON est introuvable : {fichier_json}")

    # Le document existant sert à la fois de modèle de données et de destination.
    document = json.loads(fichier_json.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("Le fichier JSON doit contenir un objet à sa racine.")

    actions = document.get("actions")

    # Prend en charge les deux structures : actions à la racine ou dans le premier module.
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

    # Une action sans identifiant est un gabarit, pas une règle à conserver dans le résultat.
    actions_existantes[:] = [
        action for action in actions_existantes
        if isinstance(action, dict) and isinstance(action.get("id"), str) and action.get("id", "")
    ]

    index_existants: dict[str, int] = {}
    for position, action in enumerate(actions_existantes):
        # L'index permet de remplacer une règle existante sans déplacer les autres.
        # Normaliser les identifiants évite de traiter RG01 et RG-01 comme deux règles.
        identifiant = action.get("id")
        if isinstance(identifiant, str) and identifiant:
            identifiant_normalise = normaliser_identifiant(identifiant)
            if identifiant_normalise in index_existants:
                raise ValueError(f"L'identifiant {identifiant} apparaît plusieurs fois dans le JSON.")
            action["id"] = identifiant_normalise
            index_existants[identifiant_normalise] = position

    # Un ordre stable rend le résultat reproductible d'une exécution à l'autre.
    extraites: list[dict[str, Any]] = []
    for chemin_markdown in sorted(dossier_rg.glob("*.md")):
        extraites.append(extraire_action(chemin_markdown, champs_action))

    # Les règles importées remplacent celles de même identifiant ou sont ajoutées ;
    # les règles existantes sans fichier Markdown correspondant restent intactes.
    for action in extraites:
        identifiant = normaliser_identifiant(action["id"])
        action["id"] = identifiant
        if identifiant in index_existants:
            actions_existantes[index_existants[identifiant]] = action
        else:
            index_existants[identifiant] = len(actions_existantes)
            actions_existantes.append(action)

    # Ne remplace que la liste d'actions, en préservant les autres données du JSON.
    if isinstance(document.get("actions"), list):
        document["actions"] = actions_existantes
    else:
        modules = document["modules"]
        modules[0]["actions"] = actions_existantes

    # Écrit le document complet après l'import pour ne pas laisser de mise à jour partielle.
    fichier_json.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return actions_existantes


def main() -> None:
    # Force UTF-8 pour conserver les caractères français dans les sorties du terminal.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    # Les étapes normales sont informatives ; les erreurs sont journalisées avec leur trace.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    parser = argparse.ArgumentParser(description="Importe les règles RG Markdown dans le référentiel JSON.")
    # Les options remplacent les chemins par défaut sans modifier le script.
    parser.add_argument("--rg", type=Path, default=DOSSIER_RG_PAR_DEFAUT)
    parser.add_argument("--json", type=Path, default=FICHIER_JSON_PAR_DEFAUT)
    arguments = parser.parse_args()

    try:
        # Affiche le bilan, puis les actions importées pour permettre leur vérification.
        logging.info("Début du processus ETL")
        actions = importer_actions(arguments.rg, arguments.json)
        logging.info("%d action(s) chargée(s) dans %s", len(actions), arguments.json)
        print(json.dumps(actions, ensure_ascii=False, indent=2))
    except Exception:
        logging.exception("Échec du processus ETL")
        raise SystemExit(1)


if __name__ == "__main__":
    main()