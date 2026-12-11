from pathlib import Path
from typing import Literal

import re

from pydantic import BaseModel, ConfigDict, field_validator, Field


class ExtractProjectInput(BaseModel):
    """Entrée validée pour l'outil d'extraction d'un projet ZIP."""

    model_config = ConfigDict(extra="forbid")

    archive_path: Path

    @field_validator("archive_path")
    @classmethod
    def archive_must_be_an_existing_zip(cls, value: Path) -> Path:
        path = value.expanduser()

        if path.suffix.lower() != ".zip":
            raise ValueError("Le fichier fourni doit avoir l'extension .zip.")

        if not path.exists():
            raise ValueError("Le fichier ZIP n'existe pas.")

        if not path.is_file():
            raise ValueError("Le chemin fourni ne désigne pas un fichier.")

        return path.resolve()


class AnalyzeProjectInput(BaseModel):
    """Entrée validée pour l'analyse d'un projet déjà extrait."""

    model_config = ConfigDict(extra="forbid")

    project_path: Path

    @field_validator("project_path")
    @classmethod
    def project_directory_must_exist(cls, value: Path) -> Path:
        path = value.expanduser()

        if not path.exists():
            raise ValueError("Le dossier du projet n'existe pas.")

        if not path.is_dir():
            raise ValueError("Le chemin fourni ne désigne pas un dossier.")

        return path.resolve()


class ApplicationInfo(BaseModel):
    """Informations statiques détectées pour une application."""

    model_config = ConfigDict(extra="forbid")

    name: str
    entrypoint: str
    framework: str
    port: int | None = None
    requirements_file: str | None = None
    dependencies: list[str] = Field(default_factory=list)


class ProjectAnalysis(BaseModel):
    """Résumé de l'analyse statique d'un projet."""

    model_config = ConfigDict(extra="forbid")

    applications: list[ApplicationInfo] = Field(default_factory=list)
    training_scripts: list[str] = Field(default_factory=list)
    data_files: list[str] = Field(default_factory=list)
    model_files: list[str] = Field(default_factory=list)
    requirements_files: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)


class UploadToMinioInput(BaseModel):
    """Paramètres validés pour envoyer des fichiers vers MinIO."""

    model_config = ConfigDict(extra="forbid")

    project_path: Path
    bucket: Literal["datasets", "models"]
    files: list[str] = Field(min_length=1, max_length=2000)

    @field_validator("project_path")
    @classmethod
    def project_directory_must_exist(cls, value: Path) -> Path:
        path = value.expanduser()

        if not path.exists():
            raise ValueError("Le dossier du projet n'existe pas.")

        if not path.is_dir():
            raise ValueError("Le chemin fourni ne désigne pas un dossier.")

        return path.resolve()


class UploadedObjectInfo(BaseModel):
    """Résumé d'un fichier envoyé dans MinIO."""

    model_config = ConfigDict(extra="forbid")

    source_file: str
    bucket: str
    object_name: str
    sha256: str
    etag: str


class CommandResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command: str
    returncode: int
    stdout: str
    stderr: str


class PrerequisitesReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    docker_ready: bool
    minikube_ready: bool
    minikube_started: bool


class DockerBuildInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_path: Path
    dockerfile_path: str = "Dockerfile"
    image_tag: str

    @field_validator("image_tag")
    @classmethod
    def image_tag_must_be_local_and_valid(cls, value: str) -> str:
        if not re.fullmatch(
            r"[a-z0-9]+(?:[._/-][a-z0-9]+)*(?::[a-z0-9][a-z0-9._-]*)?",
            value,
        ):
            raise ValueError("Le nom d'image local est invalide.")
        return value


class LoadImageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image_tag: str

    @field_validator("image_tag")
    @classmethod
    def image_tag_must_be_local_and_valid(cls, value: str) -> str:
        if not re.fullmatch(
            r"[a-z0-9]+(?:[._/-][a-z0-9]+)*(?::[a-z0-9][a-z0-9._-]*)?",
            value,
        ):
            raise ValueError("Le nom d'image local est invalide.")
        return value


KUBERNETES_NAME_PATTERN = r"^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$"


class ManifestInput(BaseModel):
    """Chemin vers un manifeste Kubernetes."""

    model_config = ConfigDict(extra="forbid")

    manifest_path: Path

    @field_validator("manifest_path")
    @classmethod
    def manifest_must_exist(cls, value: Path) -> Path:
        path = value.expanduser()

        if not path.exists() or not path.is_file():
            raise ValueError("Le manifeste n'existe pas ou n'est pas un fichier.")

        if path.suffix.lower() not in {".yaml", ".yml"}:
            raise ValueError("Le manifeste doit être un fichier YAML.")

        return path.resolve()


class ResourceQueryInput(BaseModel):
    """Entrée pour get et describe."""

    model_config = ConfigDict(extra="forbid")

    resource: Literal[
        "deployments",
        "services",
        "pods",
        "jobs",
        "replicasets",
        "events",
    ]
    name: str | None = Field(
        default=None,
        pattern=KUBERNETES_NAME_PATTERN,
    )


class PodLogsInput(BaseModel):
    """Entrée pour lire les logs d'un Pod."""

    model_config = ConfigDict(extra="forbid")

    pod_name: str = Field(pattern=KUBERNETES_NAME_PATTERN)
    container: str | None = Field(
        default=None,
        pattern=KUBERNETES_NAME_PATTERN,
    )
    tail_lines: int = Field(default=100, ge=1, le=1000)


class RolloutStatusInput(BaseModel):
    """Entrée pour suivre le déploiement d'une application."""

    model_config = ConfigDict(extra="forbid")

    deployment_name: str = Field(pattern=KUBERNETES_NAME_PATTERN)
    timeout_seconds: int = Field(default=120, ge=1, le=600)


class ApplyAuthorization(BaseModel):
    """Autorisation interne, produite par le graphe après validation humaine."""

    model_config = ConfigDict(extra="forbid")

    manifest_sha256: str
    dry_run_passed: bool
    approved_by_human: bool