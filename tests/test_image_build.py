from types import SimpleNamespace
from pathlib import Path

import pytest

import deployops.agent.image_build as image_build
from deployops.agent.schemas import (
    ApplicationDeploymentPlan,
    DeploymentPlan,
    GeneratedArtifact,
    GeneratedArtifacts,
)


def test_build_and_load_images_uses_application_dockerfile(
    tmp_path,
    monkeypatch,
):
    project = tmp_path / "project"
    generated = project / ".deployops-generated" / "revision-1"
    generated.mkdir(parents=True)
    (generated / "Dockerfile.api").write_text(
        "FROM python:3.12-slim\n",
        encoding="utf-8",
    )

    calls = []
    monkeypatch.setattr(
        image_build,
        "docker_build",
        lambda request: calls.append(("build", request)),
    )
    monkeypatch.setattr(
        image_build,
        "load_image",
        lambda request: calls.append(("load", request)),
    )

    plan = DeploymentPlan(
        applications=[
            ApplicationDeploymentPlan(
                application_name="api",
                port=8000,
            )
        ],
        reason="API détectée",
    )
    artifacts = GeneratedArtifacts(
        files=[
            GeneratedArtifact(
                relative_path="Dockerfile.api",
                content="FROM python:3.12-slim\n",
            )
        ]
    )

    tags = image_build.build_and_load_images(
        project,
        generated,
        plan,
        artifacts,
    )

    assert tags == ["deployops/api:latest"]
    assert [call[0] for call in calls] == ["build", "load"]


def test_build_and_load_images_rejects_missing_dockerfile(
    tmp_path,
    monkeypatch,
):
    project = tmp_path / "project"
    generated = project / ".deployops-generated" / "revision-1"
    generated.mkdir(parents=True)
    monkeypatch.setattr(
        image_build,
        "docker_build",
        lambda request: pytest.fail("Le build ne doit pas démarrer."),
    )

    plan = DeploymentPlan(
        applications=[
            ApplicationDeploymentPlan(
                application_name="api",
                port=8000,
            )
        ],
        reason="API détectée",
    )

    with pytest.raises(ValueError, match="Dockerfile.api"):
        image_build.build_and_load_images(
            project,
            generated,
            plan,
            GeneratedArtifacts(
                files=[
                    GeneratedArtifact(
                        relative_path="k8s/app.yaml",
                        content="kind: Deployment",
                    )
                ]
            ),
        )


def test_build_and_load_images_rejects_generated_directory_outside_project(
    tmp_path,
):
    project = tmp_path / "project"
    outside = tmp_path / "outside"
    project.mkdir()
    outside.mkdir()

    plan = DeploymentPlan(
        applications=[
            ApplicationDeploymentPlan(
                application_name="api",
                port=8000,
            )
        ],
        reason="API détectée",
    )

    with pytest.raises(ValueError, match="rester"):
        image_build.build_and_load_images(
            project,
            outside,
            plan,
            GeneratedArtifacts(
                files=[
                    GeneratedArtifact(
                        relative_path="Dockerfile.api",
                        content="FROM python:3.12-slim",
                    )
                ]
            ),
        )


def test_build_and_load_images_includes_training_image_when_requested(
    tmp_path,
    monkeypatch,
):
    project = tmp_path / "project"
    generated = project / ".deployops-generated" / "revision-1"
    generated.mkdir(parents=True)
    (generated / "Dockerfile.train").write_text(
        "FROM python:3.12-slim\n",
        encoding="utf-8",
    )
    (generated / "Dockerfile.api").write_text(
        "FROM python:3.12-slim\n",
        encoding="utf-8",
    )

    calls = []
    monkeypatch.setattr(
        image_build,
        "docker_build",
        lambda request: calls.append(("build", request.image_tag)),
    )
    monkeypatch.setattr(
        image_build,
        "load_image",
        lambda request: calls.append(("load", request.image_tag)),
    )

    plan = DeploymentPlan(
        applications=[
            ApplicationDeploymentPlan(
                application_name="api",
                port=8000,
            )
        ],
        training_required=True,
        reason="Entraîner le modèle puis déployer l'API",
    )
    artifacts = GeneratedArtifacts(
        files=[
            GeneratedArtifact(
                relative_path="Dockerfile.train",
                content="FROM python:3.12-slim\n",
            ),
            GeneratedArtifact(
                relative_path="Dockerfile.api",
                content="FROM python:3.12-slim\n",
            ),
        ]
    )

    tags = image_build.build_and_load_images(
        project,
        generated,
        plan,
        artifacts,
    )

    assert tags == [
        "deployops/training:latest",
        "deployops/api:latest",
    ]
    assert calls == [
        ("build", "deployops/training:latest"),
        ("load", "deployops/training:latest"),
        ("build", "deployops/api:latest"),
        ("load", "deployops/api:latest"),
    ]


def test_build_and_load_images_reuses_loaded_images_when_requested(
    tmp_path,
    monkeypatch,
):
    project = tmp_path / "project"
    generated = project / ".deployops-generated" / "revision-1"
    generated.mkdir(parents=True)
    for filename in ("Dockerfile.train", "Dockerfile.api"):
        (generated / filename).write_text(
            "FROM python:3.12-slim\n",
            encoding="utf-8",
        )

    monkeypatch.setenv("DEPLOYOPS_REUSE_IMAGES", "1")
    monkeypatch.setattr(image_build, "_image_is_loaded", lambda image_tag: True)
    monkeypatch.setattr(
        image_build,
        "docker_build",
        lambda request: pytest.fail(
            "L'image déjà chargée ne doit pas être reconstruite."
        ),
    )
    monkeypatch.setattr(
        image_build,
        "load_image",
        lambda request: pytest.fail(
            "L'image déjà chargée ne doit pas être rechargée."
        ),
    )

    plan = DeploymentPlan(
        applications=[
            ApplicationDeploymentPlan(application_name="api", port=8000)
        ],
        training_required=True,
        reason="Reprise du déploiement déjà validé",
    )
    artifacts = GeneratedArtifacts(
        files=[
            GeneratedArtifact(
                relative_path="Dockerfile.train",
                content="FROM python:3.12-slim\n",
            ),
            GeneratedArtifact(
                relative_path="Dockerfile.api",
                content="FROM python:3.12-slim\n",
            ),
        ]
    )

    tags = image_build.build_and_load_images(project, generated, plan, artifacts)

    assert tags == ["deployops/training:latest", "deployops/api:latest"]


def test_build_and_load_images_requires_training_dockerfile(
    tmp_path,
    monkeypatch,
):
    project = tmp_path / "project"
    generated = project / ".deployops-generated" / "revision-1"
    generated.mkdir(parents=True)
    (generated / "Dockerfile.api").write_text(
        "FROM python:3.12-slim\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        image_build,
        "docker_build",
        lambda request: pytest.fail("Le build ne doit pas démarrer."),
    )

    plan = DeploymentPlan(
        applications=[
            ApplicationDeploymentPlan(
                application_name="api",
                port=8000,
            )
        ],
        training_required=True,
        reason="L'entraînement est demandé",
    )
    artifacts = GeneratedArtifacts(
        files=[
            GeneratedArtifact(
                relative_path="Dockerfile.api",
                content="FROM python:3.12-slim\n",
            )
        ]
    )

    with pytest.raises(ValueError, match="Dockerfile.train"):
        image_build.build_and_load_images(
            project,
            generated,
            plan,
            artifacts,
        )


def test_image_is_loaded_inspects_minikube_daemon_in_container(monkeypatch):
    """Dans le conteneur, la présence de l'image se vérifie avec docker inspect."""
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setenv("DEPLOYOPS_RUNTIME", "container")
    monkeypatch.setattr(image_build.subprocess, "run", fake_run)

    assert image_build._image_is_loaded("deployops/api:latest") is True
    assert calls == [["docker", "image", "inspect", "deployops/api:latest"]]
