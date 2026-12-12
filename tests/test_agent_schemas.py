from zipfile import ZipFile

import pytest
from pydantic import ValidationError

from deployops.agent.schemas import (
    ApplicationDeploymentPlan,
    DeploymentDiagnostic,
    DeploymentPlan,
    DeploymentSubmission,
    FinalDeploymentReport,
    GeneratedArtifact,
    GeneratedArtifacts,
)


def test_deployment_submission_accepts_existing_zip(tmp_path):
    archive = tmp_path / "project.zip"
    with ZipFile(archive, "w"):
        pass

    submission = DeploymentSubmission(
        archive_path=archive,
        user_request="Déploie cette API avec deux réplicas",
    )

    assert submission.archive_path == archive.resolve()


def test_deployment_plan_rejects_replica_count_above_limit():
    with pytest.raises(ValidationError):
        ApplicationDeploymentPlan(
            application_name="churn-api",
            replicas=11,
            port=8000,
        )


def test_deployment_plan_rejects_duplicate_application_names():
    app = ApplicationDeploymentPlan(
        application_name="churn-api",
        replicas=2,
        port=8000,
    )

    with pytest.raises(ValidationError, match="uniques"):
        DeploymentPlan(
            applications=[app, app],
            reason="Plan de déploiement de test",
        )


def test_generated_artifact_rejects_path_traversal():
    with pytest.raises(ValidationError):
        GeneratedArtifact(
            relative_path="../outside.yaml",
            content="kind: Deployment",
        )


def test_generated_artifacts_reject_duplicate_paths():
    first = GeneratedArtifact(
        relative_path="k8s/app.yaml",
        content="kind: Deployment",
    )
    second = GeneratedArtifact(
        relative_path="K8S/APP.YAML",
        content="kind: Service",
    )

    with pytest.raises(ValidationError, match="uniques"):
        GeneratedArtifacts(files=[first, second])


def test_diagnostic_and_final_report_validate():
    diagnostic = DeploymentDiagnostic(
        category="ImagePullBackOff",
        summary="Le cluster ne peut pas récupérer l'image.",
        evidence=["Pod api-123 indique ImagePullBackOff"],
        proposed_fix="Vérifier le tag et charger l'image dans Minikube.",
        retryable=True,
    )
    report = FinalDeploymentReport(
        status="failure",
        summary="Le déploiement a échoué après le diagnostic.",
        correction_attempts=1,
    )

    assert diagnostic.category == "ImagePullBackOff"
    assert report.correction_attempts == 1