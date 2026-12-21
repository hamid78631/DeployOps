from __future__ import annotations

import os
import subprocess
from pathlib import Path, PurePosixPath, PureWindowsPath

from deployops.tools.audit_log import audited_tool

from deployops.schemas import (
    CommandResult,
    DockerBuildInput,
    LoadImageInput,
    PrerequisitesReport,
)
from deployops.tools.extract_project import WORKSPACE_ROOT
from deployops.tools.kubernetes_tools import kubectl_command


def running_in_container() -> bool:
    """Indique si l'agent tourne dans son conteneur (Docker Compose, phase 6).

    Dans ce mode, le CLI `docker` du conteneur parle directement au démon
    Docker de Minikube (`DOCKER_HOST=tcp://192.168.49.2:2376`, TLS) :
    les images sont construites là où le cluster les lit, sans
    `minikube image load`. Le binaire `minikube` n'est pas dans l'image :
    démarrer le cluster reste une action de la machine hôte.
    """

    return os.getenv("DEPLOYOPS_RUNTIME", "").strip().lower() == "container"


def _run_command(args: list[str], timeout: int) -> CommandResult:
    """Exécute une commande autorisée sans passer par un shell."""

    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"Commande introuvable : {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Délai dépassé pour : {args[0]}") from exc

    return CommandResult(
        command=args[0],
        returncode=result.returncode,
        stdout=result.stdout,
        stderr=result.stderr,
    )


def _ensure_project_inside_workspace(project_path: Path) -> Path:
    """Vérifie que le dossier du projet est dans l'espace DeployOps."""

    project = project_path.resolve()
    workspace = WORKSPACE_ROOT.resolve()

    if not project.is_dir():
        raise ValueError("Le dossier du projet n'existe pas.")

    if not project.is_relative_to(workspace):
        raise ValueError("Le projet est en dehors de l'espace DeployOps.")

    return project


def _safe_dockerfile_path(project: Path, dockerfile_path: str) -> Path:
    """Vérifie que le Dockerfile est un fichier du projet."""

    normalized = dockerfile_path.replace("\\", "/")
    posix_path = PurePosixPath(normalized)
    windows_path = PureWindowsPath(normalized)

    if (
        posix_path.is_absolute()
        or windows_path.is_absolute()
        or windows_path.drive
        or any(part == ".." for part in posix_path.parts)
    ):
        raise ValueError("Chemin de Dockerfile interdit.")

    dockerfile = project.joinpath(*posix_path.parts).resolve(strict=True)

    try:
        dockerfile.relative_to(project)
    except ValueError as exc:
        raise ValueError("Le Dockerfile sort du dossier du projet.") from exc

    if not dockerfile.is_file():
        raise ValueError("Le Dockerfile indiqué n'est pas un fichier.")

    return dockerfile


def _minikube_is_ready(status_text: str) -> bool:
    """Vérifie les états essentiels rapportés par minikube status."""

    status = status_text.lower()
    return all(
        f"{component}: running" in status
        for component in ("host", "kubelet", "apiserver")
    )

@audited_tool
def check_prerequisites() -> PrerequisitesReport:
    """Vérifie Docker et Minikube, et démarre Minikube si nécessaire."""

    docker_result = _run_command(["docker", "version"], timeout=30)

    if running_in_container():
        # Ici `docker version` interroge le démon de Minikube : s'il répond,
        # le nœud tourne. On vérifie ensuite l'API avec l'identité de l'agent.
        if docker_result.returncode != 0:
            raise RuntimeError(
                "Le Docker de Minikube ne répond pas. Sur la machine hôte : "
                "minikube start, puis relance l'agent."
            )
        api_result = _run_command(
            kubectl_command(["get", "--raw", "/readyz"]),
            timeout=30,
        )
        if api_result.returncode != 0:
            raise RuntimeError(
                "L'API Kubernetes ne répond pas depuis le conteneur : "
                f"{api_result.stderr.strip()}"
            )
        return PrerequisitesReport(
            docker_ready=True,
            minikube_ready=True,
            minikube_started=False,
        )

    if docker_result.returncode != 0:
        raise RuntimeError(
            "Docker ne répond pas. Démarre Docker Desktop puis réessaie."
        )

    status_result = _run_command(["minikube", "status"], timeout=30)
    started_minikube = False

    if not _minikube_is_ready(status_result.stdout + status_result.stderr):
        start_result = _run_command(
            ["minikube", "start", "--driver=docker"],
            timeout=600,
        )
        if start_result.returncode != 0:
            raise RuntimeError(
                f"Minikube n'a pas démarré : {start_result.stderr}"
            )
        started_minikube = True

    final_status = _run_command(["minikube", "status"], timeout=30)

    if not _minikube_is_ready(final_status.stdout + final_status.stderr):
        raise RuntimeError("Minikube n'est pas complètement prêt.")

    return PrerequisitesReport(
        docker_ready=True,
        minikube_ready=True,
        minikube_started=started_minikube,
    )


@audited_tool
def docker_build(request: DockerBuildInput) -> CommandResult:
    """Construit une image depuis un Dockerfile du projet."""

    if not isinstance(request, DockerBuildInput):
        request = DockerBuildInput.model_validate(request)

    project = _ensure_project_inside_workspace(request.project_path)
    dockerfile = _safe_dockerfile_path(project, request.dockerfile_path)

    result = _run_command(
        [
            "docker",
            "build",
            "--tag",
            request.image_tag,
            "--file",
            str(dockerfile),
            str(project),
        ],
        timeout=600,
    )

    if result.returncode != 0:
        raise RuntimeError(f"Échec de docker build : {result.stderr}")

    return result


@audited_tool
def load_image(request: LoadImageInput) -> CommandResult:
    """Charge dans Minikube une image construite."""

    if not isinstance(request, LoadImageInput):
        request = LoadImageInput.model_validate(request)

    if running_in_container():
        # L'image a été construite dans le démon de Minikube : on vérifie
        # seulement qu'elle y est, au lieu de la copier.
        result = _run_command(
            ["docker", "image", "inspect", "--format", "{{.Id}}", request.image_tag],
            timeout=60,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"Image absente du Docker de Minikube : {request.image_tag}"
            )
        return result

    result = _run_command(
        ["minikube", "image", "load", request.image_tag],
        timeout=600,
    )

    if result.returncode != 0:
        raise RuntimeError(f"Échec du chargement de l'image : {result.stderr}")

    return result
