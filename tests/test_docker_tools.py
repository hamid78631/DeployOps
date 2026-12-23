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


@pytest.fixture
def container_mode(monkeypatch):
    monkeypatch.setenv("DEPLOYOPS_RUNTIME", "container")
    monkeypatch.delenv("DEPLOYOPS_KUBECONFIG", raising=False)


def answer_with(monkeypatch, answers, calls=None):
    """Simule les commandes ; `answers` associe un mot de la commande à un résultat."""

    def fake_run(args, timeout):
        if calls is not None:
            calls.append(args)
        for word, (code, stdout) in answers.items():
            if word in args:
                return make_result(args, returncode=code, stdout=stdout, stderr="refus")
        return make_result(args, stdout="ok")

    monkeypatch.setattr(docker_tools, "_run_command", fake_run)


def test_container_mode_checks_cluster_without_starting_minikube(
    monkeypatch, container_mode
):
    """Dans le conteneur, l'agent ne lance jamais `minikube start`."""
    calls = []
    answer_with(monkeypatch, {"inspect": (0, "true\n")}, calls)

    report = docker_tools.check_prerequisites()

    assert report.minikube_ready is True
    assert report.minikube_started is False
    assert calls[-1] == ["kubectl", "get", "--raw", "/readyz"]
    assert not any(args[0] == "minikube" for args in calls)


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ({"version": (1, "")}, "Docker de la machine"),
        ({"inspect": (0, "false\n")}, "minikube start"),
        ({"inspect": (1, "")}, "minikube start"),
        ({"inspect": (0, "true"), "/readyz": (1, "")}, "API Kubernetes"),
    ],
)
def test_container_mode_explains_what_is_missing(
    monkeypatch, container_mode, answers, message
):
    answer_with(monkeypatch, answers)

    with pytest.raises(RuntimeError, match=message):
        docker_tools.check_prerequisites()


@pytest.mark.parametrize(
    ("docker_state", "importer"),
    [
        ("inactive", ["ctr", "--namespace", "k8s.io", "images", "import", "-"]),
        ("active", ["docker", "load"]),
    ],
)
def test_container_mode_copies_image_for_each_node_runtime(
    monkeypatch, container_mode, docker_state, importer
):
    """L'import s'adapte au moteur du nœud : containerd ou docker."""
    started = []

    class FakeSave:
        def __init__(self, args, **kwargs):
            started.append(args)
            self.stdout = SimpleNamespace(close=lambda: None)

        def wait(self, timeout=None):
            return 0

        def poll(self):
            return 0

    def fake_run(args, **kwargs):
        started.append(args)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    answer_with(monkeypatch, {"is-active": (0, docker_state + "\n")})
    monkeypatch.setattr(docker_tools.subprocess, "Popen", FakeSave)
    monkeypatch.setattr(docker_tools.subprocess, "run", fake_run)

    docker_tools.load_image(LoadImageInput(image_tag="deployops/api:latest"))

    assert started == [
        ["docker", "save", "deployops/api:latest"],
        ["docker", "exec", "--interactive", "minikube", *importer],
    ]


@pytest.mark.parametrize(
    ("copy_code", "present", "message"),
    [(1, True, "Échec du chargement"), (0, False, "Image absente")],
)
def test_container_mode_load_image_reports_failures(
    monkeypatch, container_mode, copy_code, present, message
):
    monkeypatch.setattr(
        docker_tools,
        "_copy_image_to_node",
        lambda tag, timeout: make_result(["docker"], returncode=copy_code),
    )
    monkeypatch.setattr(docker_tools, "image_in_node", lambda tag: present)

    with pytest.raises(RuntimeError, match=message):
        docker_tools.load_image(LoadImageInput(image_tag="deployops/api:latest"))
