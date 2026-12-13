from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

import yaml

from deployops.schemas import (
    ApplyAuthorization,
    CommandResult,
    ManifestInput,
    ResourceQueryInput,
)


def _read_manifest_identity(path: Path) -> tuple[str, str]:
    """Lit le type et le nom de l'unique ressource du manifeste."""

    try:
        documents = list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"Manifeste illisible : {path.name}") from exc

    documents = [document for document in documents if document is not None]

    if len(documents) != 1 or not isinstance(documents[0], dict):
        raise ValueError(
            "Chaque manifeste doit contenir exactement une ressource."
        )

    metadata = documents[0].get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError("Le manifeste ne contient pas de métadonnées valides.")

    kind = documents[0].get("kind")
    name = metadata.get("name")

    if not isinstance(kind, str) or not isinstance(name, str):
        raise ValueError("Le type ou le nom de la ressource est manquant.")

    return kind, name


def _wait_for_job(
    job_name: str,
    get_tool: Callable[[ResourceQueryInput], CommandResult],
    timeout_seconds: int,
    poll_seconds: float,
) -> tuple[bool, str]:
    """Attend que le Job affiche une complétion 1/1 ou dépasse le délai."""

    deadline = time.monotonic() + timeout_seconds
    last_output = ""

    while True:
        result = get_tool(
            ResourceQueryInput(resource="jobs", name=job_name)
        )
        if result.returncode != 0:
            return False, result.stderr

        last_output = result.stdout

        for line in last_output.splitlines():
            columns = line.split()
            if columns and columns[0] == job_name and "1/1" in columns:
                return True, last_output

        if time.monotonic() >= deadline:
            return False, f"Délai dépassé pour le Job {job_name}. {last_output}"

        time.sleep(poll_seconds)


def _job_is_complete(job_name: str, output: str) -> bool:
    """Reconnaît les formats tabulaires de kubectl get jobs."""

    for line in output.splitlines():
        columns = line.split()
        if columns and columns[0] == job_name and "1/1" in columns:
            return True
    return False


def apply_manifests_training_first(
    manifest_paths: list[str],
    manifest_digests: dict[str, str],
    training_required: bool,
    approved_by_human: bool,
    dry_run_passed: bool,
    apply_tool: Callable[
        [ManifestInput, ApplyAuthorization],
        CommandResult,
    ],
    get_tool: Callable[[ResourceQueryInput], CommandResult],
    timeout_seconds: int = 600,
    poll_seconds: float = 3,
) -> dict[str, Any]:
    """Applique le Job d'entraînement en premier et attend sa réussite."""

    if not approved_by_human:
        raise PermissionError("L'approbation humaine est obligatoire.")

    if not dry_run_passed:
        raise PermissionError("Le dry-run doit réussir avant apply.")

    resources: list[tuple[str, str, str]] = []

    for manifest_path in manifest_paths:
        kind, name = _read_manifest_identity(Path(manifest_path))
        resources.append((kind, name, manifest_path))

    jobs = [resource for resource in resources if resource[0] == "Job"]

    if training_required:
        training_jobs = [
            resource for resource in jobs
            if resource[1] == "model-training"
        ]
        if len(training_jobs) != 1:
            raise ValueError(
                "L'entraînement exige exactement un Job nommé model-training."
            )

    ordered_resources = sorted(
        resources,
        key=lambda resource: (resource[0] != "Job", resource[2]),
    )
    outputs: list[str] = []
    training_job_completed = not training_required

    for kind, name, manifest_path in ordered_resources:
        expected_digest = manifest_digests.get(manifest_path)
        if not expected_digest:
            raise PermissionError(
                f"Empreinte manquante pour {Path(manifest_path).name}."
            )

        if training_required and kind == "Job":
            existing_job = get_tool(
                ResourceQueryInput(resource="jobs", name=name)
            )
            if existing_job.returncode == 0 and _job_is_complete(
                name,
                existing_job.stdout,
            ):
                outputs.append(
                    f"Job {name} déjà terminé; ressource existante réutilisée."
                )
                training_job_completed = True
                continue

        result = apply_tool(
            ManifestInput(manifest_path=Path(manifest_path)),
            ApplyAuthorization(
                manifest_sha256=expected_digest,
                dry_run_passed=True,
                approved_by_human=True,
            ),
        )

        output = result.stdout if result.returncode == 0 else result.stderr
        outputs.append(output)

        if result.returncode != 0:
            return {
                "apply_outputs": outputs,
                "apply_succeeded": False,
                "training_job_completed": False,
            }

        if training_required and kind == "Job":
            completed, job_output = _wait_for_job(
                name,
                get_tool,
                timeout_seconds,
                poll_seconds,
            )
            outputs.append(job_output)
            if not completed:
                return {
                    "apply_outputs": outputs,
                    "apply_succeeded": False,
                    "training_job_completed": False,
                }
            training_job_completed = True

    return {
        "apply_outputs": outputs,
        "apply_succeeded": True,
        "training_job_completed": training_job_completed,
    }
