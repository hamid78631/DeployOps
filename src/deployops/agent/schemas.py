from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from deployops.schemas import ExtractProjectInput, KUBERNETES_NAME_PATTERN


class DeploymentSubmission(BaseModel):
    """Demande initiale envoyée à l'agent."""

    model_config = ConfigDict(extra="forbid")

    archive_path: Path
    user_request: str = Field(min_length=3, max_length=2000)

    @field_validator("archive_path")
    @classmethod
    def archive_must_be_a_valid_zip(cls, value: Path) -> Path:
        return ExtractProjectInput(archive_path=value).archive_path


class ApplicationDeploymentPlan(BaseModel):
    """Paramètres autorisés pour déployer une application."""

    model_config = ConfigDict(extra="forbid")

    application_name: str = Field(
        min_length=1,
        max_length=63,
        pattern=KUBERNETES_NAME_PATTERN,
    )
    replicas: int = Field(default=1, ge=1, le=10)
    port: int = Field(ge=1, le=65535)
    exposure: Literal["ClusterIP", "NodePort"] = "ClusterIP"
    cpu_request: Literal["100m", "250m", "500m"] = "100m"
    memory_request: Literal["128Mi", "256Mi", "512Mi", "1Gi"] = "256Mi"


class DeploymentPlan(BaseModel):
    """Plan structuré produit pour les applications du projet."""

    model_config = ConfigDict(extra="forbid")

    applications: list[ApplicationDeploymentPlan] = Field(
        min_length=1,
        max_length=10,
    )
    training_required: bool = False
    reason: str = Field(min_length=3, max_length=500)

    @model_validator(mode="after")
    def application_names_must_be_unique(self) -> DeploymentPlan:
        names = [
            application.application_name
            for application in self.applications
        ]
        if len(names) != len(set(names)):
            raise ValueError("Les noms d'applications doivent être uniques.")
        return self


class GeneratedArtifact(BaseModel):
    """Un fichier généré par l'agent, avant validation humaine."""

    model_config = ConfigDict(extra="forbid")

    relative_path: str = Field(min_length=1, max_length=240)
    content: str = Field(max_length=1_000_000)

    @field_validator("relative_path")
    @classmethod
    def path_must_be_relative_and_safe(cls, value: str) -> str:
        normalized = value.replace("\\", "/")
        posix_path = PurePosixPath(normalized)
        windows_path = PureWindowsPath(normalized)

        if (
            posix_path.is_absolute()
            or windows_path.is_absolute()
            or windows_path.drive
            or any(part in {"", ".", ".."} for part in posix_path.parts)
            or any(":" in part for part in posix_path.parts)
        ):
            raise ValueError("Le chemin du fichier généré est interdit.")

        return posix_path.as_posix()


class GeneratedArtifacts(BaseModel):
    """Ensemble borné de fichiers générés."""

    model_config = ConfigDict(extra="forbid")

    files: list[GeneratedArtifact] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def generated_paths_must_be_unique(self) -> GeneratedArtifacts:
        paths = [item.relative_path.casefold() for item in self.files]
        if len(paths) != len(set(paths)):
            raise ValueError(
                "Les chemins des fichiers générés doivent être uniques."
            )
        return self


class DeploymentDiagnostic(BaseModel):
    """Diagnostic structuré d'un échec Kubernetes."""

    model_config = ConfigDict(extra="forbid")

    category: Literal[
        "ImagePullBackOff",
        "CrashLoopBackOff",
        "OOMKilled",
        "ReadinessProbeFailed",
        "SecretMissing",
        "Unknown",
    ]
    summary: str = Field(min_length=3, max_length=1000)
    evidence: list[str] = Field(default_factory=list, max_length=20)
    proposed_fix: str = Field(min_length=3, max_length=2000)
    retryable: bool = False


class FinalDeploymentReport(BaseModel):
    """Résultat final communiqué à l'utilisateur."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success", "failure", "blocked"]
    summary: str = Field(min_length=3, max_length=2000)
    pods: list[str] = Field(default_factory=list, max_length=100)
    services: list[str] = Field(default_factory=list, max_length=100)
    correction_attempts: int = Field(default=0, ge=0, le=10)
    model_location: str | None = None
    audit_prefix: str | None = None