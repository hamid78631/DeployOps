from __future__ import annotations

import json
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

from langgraph.types import Command

from deployops.agent.graph import build_agent_graph
from deployops.agent.schemas import DeploymentSubmission
from deployops.tools.audit_log import AUDIT_BUCKET, _get_minio_client

STEP_LABELS = {
    "extract": "Extraction du projet",
    "analyze": "Analyse du projet",
    "store_assets": "Envoi des données vers MinIO",
    "plan": "Plan de déploiement",
    "generate": "Génération des fichiers",
    "dry_run": "Dry-run Kubernetes",
    "human_review": "Validation humaine",
    "blocked": "Déploiement bloqué",
    "build_images": "Construction des images",
    "apply": "Application sur le cluster",
    "observe": "Observation du cluster",
    "diagnose": "Diagnostic de l'échec",
    "prepare_repair": "Préparation de la correction",
    "success_report": "Rapport de succès",
    "failure_report": "Rapport d'échec",
}


def save_upload(name: str, data: bytes) -> Path:
    """Enregistre le zip envoyé dans un dossier temporaire."""

    safe_name = Path(name).name or "project.zip"
    folder = Path(tempfile.mkdtemp(prefix="deployops-ui-"))
    target = folder / safe_name
    target.write_bytes(data)
    return target


def discard_upload(archive_path: Path) -> None:
    """Supprime le dossier temporaire créé par `save_upload`.

    L'agent ne lit le zip qu'à l'étape `extract` : il travaille ensuite sur
    sa copie extraite. Seuls les dossiers `deployops-ui-*` du répertoire
    temporaire sont supprimés, jamais un autre chemin.
    """

    folder = Path(archive_path).resolve().parent
    temp_root = Path(tempfile.gettempdir()).resolve()
    if folder.parent == temp_root and folder.name.startswith("deployops-ui-"):
        shutil.rmtree(folder, ignore_errors=True)


def new_session() -> tuple[Any, dict[str, Any]]:
    """Crée un agent et une configuration de session unique."""

    agent = build_agent_graph()
    config = {"configurable": {"thread_id": uuid4().hex}}
    return agent, config


def start_payload(archive_path: Path, user_request: str) -> dict[str, Any]:
    submission = DeploymentSubmission(
        archive_path=archive_path,
        user_request=user_request,
    )
    return {"submission": submission}


def resume_payload(
    decision: str,
    modification_request: str | None = None,
) -> Command:
    answer: dict[str, str] = {"decision": decision}
    if decision == "modify":
        answer["modification_request"] = (modification_request or "").strip()
    return Command(resume=answer)


def run_steps(
    agent: Any,
    payload: Any,
    config: dict[str, Any],
) -> Iterator[str]:
    """Exécute l'agent et renvoie le nom de chaque étape terminée."""

    for chunk in agent.stream(payload, config, stream_mode="updates"):
        for node_name in chunk:
            if node_name != "__interrupt__":
                yield node_name


def get_outcome(agent: Any, config: dict[str, Any]) -> dict[str, Any]:
    """Dit si l'agent attend une validation ou s'il a fini."""

    snapshot = agent.get_state(config)

    for task in snapshot.tasks:
        for interruption in task.interrupts:
            return {"kind": "review", "review": interruption.value}

    values = snapshot.values or {}
    return {
        "kind": "done",
        "report": values.get("final_report"),
        "error": values.get("error"),
    }


def report_to_dict(report: Any) -> dict[str, Any]:
    if report is None:
        return {}
    if hasattr(report, "model_dump"):
        return report.model_dump()
    return dict(report)


def read_audit_events(limit: int = 100) -> list[dict[str, Any]]:
    """Lit les derniers événements du bucket MinIO `audit`."""

    client = _get_minio_client()
    if not client.bucket_exists(AUDIT_BUCKET):
        return []

    objects = [
        item
        for item in client.list_objects(AUDIT_BUCKET, recursive=True)
        if item.object_name and item.object_name.endswith(".json")
    ]
    objects.sort(key=lambda item: item.object_name, reverse=True)

    events: list[dict[str, Any]] = []
    for item in objects[:limit]:
        response = client.get_object(AUDIT_BUCKET, item.object_name)
        try:
            events.append(json.loads(response.read().decode("utf-8")))
        finally:
            response.close()
            response.release_conn()
    return events


def minio_configured() -> bool:
    from dotenv import load_dotenv

    load_dotenv()
    return all(
        os.getenv(name)
        for name in (
            "MINIO_ENDPOINT",
            "MINIO_ROOT_USER",
            "MINIO_ROOT_PASSWORD",
        )
    )
