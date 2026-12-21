from __future__ import annotations

import os
import subprocess
from pathlib import Path

from deployops.agent.schemas import DeploymentPlan, GeneratedArtifacts
from deployops.schemas import DockerBuildInput, LoadImageInput
from deployops.tools.docker_tools import docker_build, load_image, running_in_container


def _resolve_dockerfile(
    project_root: Path,
    generated_root: Path,
    artifacts: GeneratedArtifacts,
    expected_name: str,
) -> tuple[Path, str]:
    """Trouve un Dockerfile généré et vérifie qu'il reste dans le projet."""

    matches = [
        artifact
        for artifact in artifacts.files
        if Path(artifact.relative_path).name == expected_name
    ]

    if len(matches) != 1:
        raise ValueError(
            f"Il faut exactement un fichier {expected_name}."
        )

    dockerfile = (generated_root / matches[0].relative_path).resolve()

    try:
        dockerfile.relative_to(generated_root)
        dockerfile.relative_to(project_root)
    except ValueError as exc:
        raise ValueError(
            "Le Dockerfile sort du dossier du projet ou des artefacts."
        ) from exc

    if not dockerfile.is_file():
        raise ValueError(f"Le Dockerfile {expected_name} est introuvable.")

    relative_path = dockerfile.relative_to(project_root).as_posix()
    return dockerfile, relative_path


def _build_and_load(
    project_root: Path,
    dockerfile_path: str,
    image_tag: str,
) -> None:
    """Construit une image puis la charge dans Minikube."""

    docker_build(
        DockerBuildInput(
            project_path=project_root,
            dockerfile_path=dockerfile_path,
            image_tag=image_tag,
        )
    )
    load_image(LoadImageInput(image_tag=image_tag))


def _image_is_loaded(image_tag: str) -> bool:
    """Vérifie si l'image taguée existe déjà dans le cache Minikube."""

    if running_in_container():
        try:
            inspect = subprocess.run(
                ["docker", "image", "inspect", image_tag],
                capture_output=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return inspect.returncode == 0

    try:
        result = subprocess.run(
            ["minikube", "image", "ls"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False

    if result.returncode != 0:
        return False

    return any(
        line.strip().removeprefix("docker.io/") == image_tag
        for line in result.stdout.splitlines()
    )


def build_and_load_images(
    project_path: Path,
    generated_directory: Path,
    plan: DeploymentPlan,
    artifacts: GeneratedArtifacts,
) -> list[str]:
    """Construit et charge les images des applications et de l'entraînement."""

    project_root = project_path.resolve()
    generated_root = generated_directory.resolve()

    try:
        generated_root.relative_to(project_root)
    except ValueError as exc:
        raise ValueError(
            "Le dossier généré doit rester dans le dossier du projet."
        ) from exc

    image_tags: list[str] = []
    reuse_images = (
        os.getenv("DEPLOYOPS_REUSE_IMAGES", "").lower()
        in {"1", "true", "yes"}
    )

    def build_unless_reusing_loaded_image(
        dockerfile_path: str,
        image_tag: str,
    ) -> None:
        if reuse_images and _image_is_loaded(image_tag):
            return
        _build_and_load(project_root, dockerfile_path, image_tag)

    if plan.training_required:
        _, training_dockerfile_path = _resolve_dockerfile(
            project_root,
            generated_root,
            artifacts,
            "Dockerfile.train",
        )
        training_tag = "deployops/training:latest"
        build_unless_reusing_loaded_image(
            training_dockerfile_path,
            training_tag,
        )
        image_tags.append(training_tag)

    for application in plan.applications:
        expected_name = f"Dockerfile.{application.application_name}"
        _, dockerfile_path = _resolve_dockerfile(
            project_root,
            generated_root,
            artifacts,
            expected_name,
        )
        image_tag = f"deployops/{application.application_name}:latest"
        build_unless_reusing_loaded_image(dockerfile_path, image_tag)
        image_tags.append(image_tag)

    return image_tags
