from __future__ import annotations

import argparse
import json
import sys
from typing import Any
from uuid import uuid4

from langgraph.types import Command

from deployops.agent.graph import build_agent_graph
from deployops.agent.schemas import DeploymentSubmission


def _display_review(review: dict[str, Any]) -> None:
    """Affiche le plan et les fichiers pour que l'utilisateur les examine."""

    print("\n=== Plan de déploiement ===")
    print(json.dumps(review.get("plan", {}), ensure_ascii=False, indent=2))

    print("\n=== Fichiers générés ===")
    print(json.dumps(review.get("artifacts", {}), ensure_ascii=False, indent=2))

    if review.get("diagnostic"):
        print("\n=== Diagnostic précédent ===")
        print(
            json.dumps(
                review["diagnostic"],
                ensure_ascii=False,
                indent=2,
            )
        )

    print("\nDry-run réussi :", review.get("dry_run_passed", False))
    if review.get("dry_run_output"):
        print(review["dry_run_output"])


def _ask_human_decision(review: dict[str, Any]) -> dict[str, str]:
    """Demande approbation, modification ou refus à l'utilisateur."""

    _display_review(review)

    while True:
        decision = input(
            "\nChoix : [a] approuver, [m] modifier, [r] refuser : "
        ).strip().lower()

        if decision in {"a", "approve", "approuver"}:
            return {"decision": "approve"}

        if decision in {"r", "reject", "refuser"}:
            return {"decision": "reject"}

        if decision in {"m", "modify", "modifier"}:
            modification = input(
                "Décris la modification demandée : "
            ).strip()
            if len(modification) >= 3:
                return {
                    "decision": "modify",
                    "modification_request": modification,
                }
            print("La demande doit contenir au moins 3 caractères.")

        else:
            print("Choix invalide. Réponds par a, m ou r.")


def _print_final_report(report: Any) -> int:
    """Affiche le rapport et renvoie le code de sortie du CLI."""

    if hasattr(report, "model_dump_json"):
        output = report.model_dump_json(indent=2)
        status = report.status
    elif isinstance(report, dict):
        output = json.dumps(report, ensure_ascii=False, indent=2)
        status = report.get("status")
    else:
        print("Le graphe n'a pas produit de rapport final.", file=sys.stderr)
        return 1

    print("\n=== Rapport final DeployOps ===")
    print(output)

    if status == "success":
        return 0
    if status == "blocked":
        return 2
    return 1


def main(argv: list[str] | None = None) -> int:
    """Lance un déploiement et gère les demandes de validation humaine."""

    parser = argparse.ArgumentParser(
        prog="deployops",
        description=(
            "Analyse un projet ZIP, prépare ses fichiers de déploiement "
            "et demande une validation humaine avant application."
        ),
    )
    parser.add_argument(
        "archive",
        help="Chemin vers l'archive ZIP du projet.",
    )
    parser.add_argument(
        "request",
        help="Demande de déploiement, entre guillemets si elle contient des espaces.",
    )
    args = parser.parse_args(argv)

    try:
        submission = DeploymentSubmission(
            archive_path=args.archive,
            user_request=args.request,
        )

        agent = build_agent_graph()
        config = {
            "configurable": {
                "thread_id": uuid4().hex,
            }
        }
        payload: Any = {"submission": submission}

        while True:
            result = agent.invoke(payload, config)
            interruptions = result.get("__interrupt__", [])

            if interruptions:
                review = interruptions[0].value
                decision = _ask_human_decision(review)
                payload = Command(resume=decision)
                continue

            return _print_final_report(result.get("final_report"))

    except KeyboardInterrupt:
        print("\nDéploiement interrompu par l'utilisateur.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"Erreur DeployOps : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())