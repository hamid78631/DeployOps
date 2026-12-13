from __future__ import annotations

from typing import Literal, TypedDict

from deployops.agent.schemas import (
    DeploymentDiagnostic,
    DeploymentPlan,
    DeploymentSubmission,
    FinalDeploymentReport,
    GeneratedArtifacts,
)
from deployops.schemas import ProjectAnalysis, UploadedObjectInfo


class AgentState(TypedDict, total=False):
    """Données conservées entre les étapes d'une session DeployOps."""

    submission: DeploymentSubmission
    project_path: str
    analysis: ProjectAnalysis
    uploaded_assets: list[UploadedObjectInfo]
    plan: DeploymentPlan
    artifacts: GeneratedArtifacts

    dry_run_output: str
    dry_run_passed: bool
    human_decision: Literal["approve", "modify", "reject"]
    modification_request: str
    correction_attempts: int
    repair_iterations: int
    diagnostic: DeploymentDiagnostic

    artifact_revision: int
    generated_directory: str
    manifest_paths: list[str]
    manifest_digests: dict[str, str]

    image_tags: list[str]
    apply_outputs: list[str]
    apply_succeeded: bool
    training_job_completed: bool

    observed_pods: list[str]
    observed_services: list[str]
    observation_output: str
    deployment_healthy: bool

    final_report: FinalDeploymentReport
    error: str


INITIAL_CORRECTION_ATTEMPTS = 0