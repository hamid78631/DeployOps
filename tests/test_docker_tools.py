from importlib import import_module
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from deployops.schemas import (
    CommandResult,
    DockerBuildInput,
    LoadImageInput,
)


docker_tools = import_module("deployops.tools.docker_tools")


def test_command_output_decoding_tolerates_docker_unicode(monkeypatch):
    captured = {}

    def fake_run(args, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(docker_tools.subprocess, "run", fake_run)

    result = docker_tools._run_command(["docker", "version"], timeout=5)

    assert result.stdout == "ok"
    assert captured["encoding"] == "utf-8"
    assert captured["errors"] == "replace"


def make_result(args, returncode=0, stdout="", stderr=""):
    """Crée un résultat simulé de commande."""
    return CommandResult(
        command=args[0],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


def test_minikube_is_ready_requires_all_components():
    """Vérifie que les trois composants Minikube doivent être Running."""
    ready_status = (
        "host: Running\n"
        "kubelet: Running\n"
        "apiserver: Running\n"
    )
    stopped_status = (
        "host: Running\n"
        "kubelet: Running\n"
        "apiserver: Stopped\n"
    )

    assert docker_tools._minikube_is_ready(ready_status) is True
    assert docker_tools._minikube_is_ready(stopped_status) is False


def test_check_prerequisites_starts_minikube_if_needed(monkeypatch):
    """Vérifie que Minikube démarre si Docker fonctionne et que le cluster est arrêté."""
    calls = []
    status_count = 0

    def fake_run_command(args, timeout):
        nonlocal status_count
        calls.append(args)

        if args == ["docker", "version"]:
            return make_result(args, stdout="Docker client and server")

        if args == ["minikube", "status"]:
            status_count += 1

            if status_count == 1:
                return make_result(
                    args,
                    stdout="host: Stopped\nkubelet: Stopped\napiserver: Stopped\n",
                )

            return make_result(
                args,
                stdout="host: Running\nkubelet: Running\napiserver: Running\n",
            )

        if args == ["minikube", "start", "--driver=docker"]:
            return make_result(args, stdout="Minikube started")

        raise AssertionError(f"Commande inattendue : {args}")

    monkeypatch.setattr(docker_tools, "_run_command", fake_run_command)

    report = docker_tools.check_prerequisites()

    assert report.docker_ready is True
    assert report.minikube_ready is True
    assert report.minikube_started is True
    assert ["minikube", "start", "--driver=docker"] in calls


def test_check_prerequisites_stops_if_docker_is_unavailable(monkeypatch):
    """Vérifie que l'outil s'arrête si Docker ne répond pas."""
    calls = []

    def fake_run_command(args, timeout):
        calls.append(args)
        return make_result(args, returncode=1, stderr="Docker is stopped")

    monkeypatch.setattr(docker_tools, "_run_command", fake_run_command)

    with pytest.raises(RuntimeError, match="Docker ne répond pas"):
        docker_tools.check_prerequisites()

    assert calls == [["docker", "version"]]


def test_docker_build_uses_the_validated_project_and_dockerfile(
    tmp_path,
    monkeypatch,
):
    """Vérifie que docker_build prépare la bonne commande Docker."""
    workspace = tmp_path / "workspaces"
    project = workspace / "churn"
    project.mkdir(parents=True)

    dockerfile = project / "Dockerfile.api"
    dockerfile.write_text("FROM python:3.12-slim\n", encoding="utf-8")

    monkeypatch.setattr(docker_tools, "WORKSPACE_ROOT", workspace)

    calls = []

    def fake_run_command(args, timeout):
        calls.append((args, timeout))
        return make_result(args, stdout="Image built")

    monkeypatch.setattr(docker_tools, "_run_command", fake_run_command)

    request = DockerBuildInput(
        project_path=project,
        dockerfile_path="Dockerfile.api",
        image_tag="deployops/churn-api:v1",
    )

    result = docker_tools.docker_build(request)

    assert result.stdout == "Image built"
    assert calls[0][0] == [
        "docker",
        "build",
        "--tag",
        "deployops/churn-api:v1",
        "--file",
        str(dockerfile.resolve()),
        str(project.resolve()),
    ]
    assert calls[0][1] == 600


def test_docker_build_rejects_dockerfile_outside_project(
    tmp_path,
    monkeypatch,
):
    """Vérifie que docker_build refuse un chemin ../ vers un autre Dockerfile."""
    workspace = tmp_path / "workspaces"
    project = workspace / "churn"
    project.mkdir(parents=True)

    monkeypatch.setattr(docker_tools, "WORKSPACE_ROOT", workspace)

    def unexpected_command(args, timeout):
        raise AssertionError("Aucune commande Docker ne doit être lancée.")

    monkeypatch.setattr(docker_tools, "_run_command", unexpected_command)

    request = DockerBuildInput(
        project_path=project,
        dockerfile_path="../Dockerfile",
        image_tag="deployops/churn-api:v1",
    )

    with pytest.raises(ValueError, match="interdit"):
        docker_tools.docker_build(request)


def test_load_image_calls_minikube_with_the_image_tag(monkeypatch):
    """Vérifie que load_image transmet le tag à Minikube."""
    calls = []

    def fake_run_command(args, timeout):
        calls.append((args, timeout))
        return make_result(args, stdout="Image loaded")

    monkeypatch.setattr(docker_tools, "_run_command", fake_run_command)

    request = LoadImageInput(image_tag="deployops/churn-api:v1")

    result = docker_tools.load_image(request)

    assert result.stdout == "Image loaded"
    assert calls == [
        (
            ["minikube", "image", "load", "deployops/churn-api:v1"],
            600,
        )
    ]


def test_image_tag_rejects_unexpected_characters(tmp_path):
    """Vérifie que Pydantic refuse un tag contenant une chaîne inattendue."""
    project = tmp_path / "project"
    project.mkdir()

    with pytest.raises(ValidationError):
        DockerBuildInput(
            project_path=project,
            image_tag="api; remove files",
        )


# ── Mode conteneur (phase 6) ─────────────────────────────────────────────


def test_container_mode_checks_api_without_starting_minikube(monkeypatch):
    """Dans le conteneur, l'agent ne lance jamais `minikube start`."""
    calls = []

    def fake_run(args, timeout):
        calls.append(args)
        return make_result(args, stdout="ok")

    monkeypatch.setenv("DEPLOYOPS_RUNTIME", "container")
    monkeypatch.delenv("DEPLOYOPS_KUBECONFIG", raising=False)
    monkeypatch.delenv("DEPLOYOPS_KUBE_SERVER", raising=False)
    monkeypatch.setattr(docker_tools, "_run_command", fake_run)

    report = docker_tools.check_prerequisites()

    assert report.minikube_ready is True
    assert report.minikube_started is False
    assert calls == [
        ["docker", "version"],
        ["kubectl", "get", "--raw", "/readyz"],
    ]
    assert not any(args[0] == "minikube" for args in calls)


def test_container_mode_reports_a_stopped_cluster(monkeypatch):
    """Si le démon de Minikube ne répond pas, l'erreur dit quoi faire sur l'hôte."""

    monkeypatch.setenv("DEPLOYOPS_RUNTIME", "container")
    monkeypatch.setattr(
        docker_tools,
        "_run_command",
        lambda args, timeout: make_result(args, returncode=1, stderr="refused"),
    )

    with pytest.raises(RuntimeError, match="minikube start"):
        docker_tools.check_prerequisites()


def test_container_mode_load_image_only_inspects_minikube_daemon(monkeypatch):
    """L'image est déjà dans Minikube : pas de `minikube image load`."""
    calls = []

    def fake_run(args, timeout):
        calls.append(args)
        return make_result(args, stdout="sha256:abc")

    monkeypatch.setenv("DEPLOYOPS_RUNTIME", "container")
    monkeypatch.setattr(docker_tools, "_run_command", fake_run)

    docker_tools.load_image(LoadImageInput(image_tag="deployops/api:latest"))

    assert calls == [
        ["docker", "image", "inspect", "--format", "{{.Id}}", "deployops/api:latest"]
    ]


def test_container_mode_load_image_fails_when_image_is_missing(monkeypatch):
    monkeypatch.setenv("DEPLOYOPS_RUNTIME", "container")
    monkeypatch.setattr(
        docker_tools,
        "_run_command",
        lambda args, timeout: make_result(args, returncode=1),
    )

    with pytest.raises(RuntimeError, match="Image absente"):
        docker_tools.load_image(LoadImageInput(image_tag="deployops/api:latest"))
