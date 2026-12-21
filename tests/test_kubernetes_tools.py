from hashlib import sha256
from importlib import import_module

import pytest

from deployops.schemas import (
    ApplyAuthorization,
    CommandResult,
    ManifestInput,
    PodLogsInput,
    ResourceQueryInput,
    RolloutStatusInput,
)


kubernetes_tools = import_module("deployops.tools.kubernetes_tools")


def make_result(args, returncode=0, stdout="ok", stderr=""):
    """Crée un résultat simulé de kubectl."""
    return CommandResult(
        command="kubectl",
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


def make_manifest(tmp_path, monkeypatch, namespace="deployops-target"):
    """Crée un manifeste de test dans un espace de travail temporaire."""
    workspace = tmp_path / "workspace"
    project = workspace / "project"
    project.mkdir(parents=True)

    manifest = project / "deployment.yaml"
    namespace_line = (
        f"  namespace: {namespace}\n"
        if namespace is not None
        else ""
    )

    manifest.write_text(
        "apiVersion: apps/v1\n"
        "kind: Deployment\n"
        "metadata:\n"
        "  name: demo\n"
        f"{namespace_line}",
        encoding="utf-8",
    )

    monkeypatch.setattr(kubernetes_tools, "WORKSPACE_ROOT", workspace)
    return workspace, manifest


def test_dry_run_uses_server_and_fixed_namespace(tmp_path, monkeypatch):
    """Vérifie que le dry-run est serveur et impose deployops-target."""
    _, manifest = make_manifest(tmp_path, monkeypatch)
    calls = []

    def fake_run_kubectl(args, timeout=60):
        calls.append((args, timeout))
        return make_result(args, stdout="deployment/demo configured")

    monkeypatch.setattr(kubernetes_tools, "_run_kubectl", fake_run_kubectl)

    result = kubernetes_tools.kubectl_dry_run(
        ManifestInput(manifest_path=manifest)
    )

    assert result.returncode == 0
    assert calls == [
        (
            [
                "apply",
                "--dry-run=server",
                "--namespace",
                "deployops-target",
                "--filename",
                str(manifest.resolve()),
            ],
            120,
        )
    ]


def test_dry_run_rejects_manifest_in_other_namespace(tmp_path, monkeypatch):
    """Vérifie qu'un manifeste destiné à default est refusé."""
    _, manifest = make_manifest(
        tmp_path,
        monkeypatch,
        namespace="default",
    )

    with pytest.raises(ValueError, match="Namespace interdit"):
        kubernetes_tools.kubectl_dry_run(
            ManifestInput(manifest_path=manifest)
        )


def test_dry_run_rejects_kind_outside_allowlist(tmp_path, monkeypatch):
    """Vérifie qu'un type de ressource non autorisé est refusé."""
    workspace, manifest = make_manifest(tmp_path, monkeypatch)
    manifest.write_text(
        "apiVersion: v1\n"
        "kind: Namespace\n"
        "metadata:\n"
        "  name: other\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Type de ressource interdit"):
        kubernetes_tools.kubectl_dry_run(
            ManifestInput(manifest_path=manifest)
        )


def test_dry_run_rejects_manifest_outside_workspace(tmp_path, monkeypatch):
    """Vérifie que l'outil ne lit pas un manifeste hors de l'espace DeployOps."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside_manifest = tmp_path / "outside.yaml"
    outside_manifest.write_text(
        "apiVersion: apps/v1\n"
        "kind: Deployment\n"
        "metadata:\n"
        "  name: demo\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(kubernetes_tools, "WORKSPACE_ROOT", workspace)

    with pytest.raises(ValueError, match="espace de travail"):
        kubernetes_tools.kubectl_dry_run(
            ManifestInput(manifest_path=outside_manifest)
        )


def test_apply_rejects_without_human_approval(tmp_path, monkeypatch):
    """Vérifie que l'application exige dry-run réussi et accord humain."""
    _, manifest = make_manifest(tmp_path, monkeypatch)
    request = ManifestInput(manifest_path=manifest)
    digest = sha256(manifest.read_bytes()).hexdigest()

    authorization = ApplyAuthorization(
        manifest_sha256=digest,
        dry_run_passed=True,
        approved_by_human=False,
    )

    with pytest.raises(PermissionError, match="humain"):
        kubernetes_tools.kubectl_apply(request, authorization)


def test_apply_rejects_manifest_changed_after_approval(tmp_path, monkeypatch):
    """Vérifie que l'approbation ne s'applique pas à un YAML modifié."""
    _, manifest = make_manifest(tmp_path, monkeypatch)
    request = ManifestInput(manifest_path=manifest)

    authorization = ApplyAuthorization(
        manifest_sha256="empreinte-differente",
        dry_run_passed=True,
        approved_by_human=True,
    )

    with pytest.raises(PermissionError, match="a changé"):
        kubernetes_tools.kubectl_apply(request, authorization)


def test_apply_runs_only_with_matching_authorization(tmp_path, monkeypatch):
    """Vérifie que le bon manifeste approuvé est appliqué au namespace fixe."""
    _, manifest = make_manifest(tmp_path, monkeypatch)
    request = ManifestInput(manifest_path=manifest)
    digest = sha256(manifest.read_bytes()).hexdigest()
    calls = []

    authorization = ApplyAuthorization(
        manifest_sha256=digest,
        dry_run_passed=True,
        approved_by_human=True,
    )

    def fake_run_kubectl(args, timeout=60):
        calls.append((args, timeout))
        return make_result(args, stdout="deployment/demo configured")

    monkeypatch.setattr(kubernetes_tools, "_run_kubectl", fake_run_kubectl)

    result = kubernetes_tools.kubectl_apply(request, authorization)

    assert result.returncode == 0
    assert calls == [
        (
            [
                "apply",
                "--namespace",
                "deployops-target",
                "--filename",
                str(manifest.resolve()),
            ],
            120,
        )
    ]


def test_get_uses_fixed_namespace_and_allowed_resource(monkeypatch):
    """Vérifie que get utilise une ressource autorisée dans le namespace fixe."""
    calls = []

    def fake_run_kubectl(args, timeout=60):
        calls.append(args)
        return make_result(args, stdout="api-123")

    monkeypatch.setattr(kubernetes_tools, "_run_kubectl", fake_run_kubectl)

    request = ResourceQueryInput(resource="pods", name="api-123")
    kubernetes_tools.kubectl_get(request)

    assert calls == [
        [
            "get",
            "pods",
            "api-123",
            "--namespace",
            "deployops-target",
            "--output",
            "wide",
        ]
    ]


def test_describe_requires_resource_name():
    """Vérifie que describe refuse une ressource sans nom précis."""
    request = ResourceQueryInput(resource="deployments")

    with pytest.raises(ValueError, match="nom de ressource"):
        kubernetes_tools.kubectl_describe(request)


def test_logs_uses_requested_pod_container_and_tail(monkeypatch):
    """Vérifie que logs limite les lignes et impose le namespace."""
    calls = []

    def fake_run_kubectl(args, timeout=60):
        calls.append(args)
        return make_result(args, stdout="log line")

    monkeypatch.setattr(kubernetes_tools, "_run_kubectl", fake_run_kubectl)

    request = PodLogsInput(
        pod_name="api-123",
        container="api",
        tail_lines=50,
    )
    kubernetes_tools.kubectl_logs(request)

    assert calls == [
        [
            "logs",
            "api-123",
            "--namespace",
            "deployops-target",
            "--tail",
            "50",
            "--container",
            "api",
        ]
    ]


def test_rollout_status_uses_deployment_and_timeout(monkeypatch):
    """Vérifie que rollout_status utilise le délai et Deployment attendus."""
    calls = []

    def fake_run_kubectl(args, timeout=60):
        calls.append((args, timeout))
        return make_result(args, stdout="successfully rolled out")

    monkeypatch.setattr(kubernetes_tools, "_run_kubectl", fake_run_kubectl)

    request = RolloutStatusInput(
        deployment_name="churn-api",
        timeout_seconds=90,
    )
    kubernetes_tools.kubectl_rollout_status(request)

    assert calls == [
        (
            [
                "rollout",
                "status",
                "deployment/churn-api",
                "--namespace",
                "deployops-target",
                "--timeout=90s",
            ],
            100,
        )
    ]

def test_dry_run_rejects_secret_like_the_rbac(tmp_path, monkeypatch):
    """Le Role deployops-agent n'a aucun droit sur les Secrets : l'outil les refuse."""
    workspace, manifest = make_manifest(tmp_path, monkeypatch)
    manifest.write_text(
        "apiVersion: v1\n"
        "kind: Secret\n"
        "metadata:\n"
        "  name: api-key\n"
        "  namespace: deployops-target\n"
        "stringData:\n"
        "  key: factice\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Type de ressource interdit"):
        kubernetes_tools.kubectl_dry_run(
            ManifestInput(manifest_path=manifest)
        )


def test_kubectl_command_overrides_api_server_for_the_container(tmp_path, monkeypatch):
    """Dans le conteneur, l'API est jointe par le réseau Docker `minikube`."""

    kubeconfig = tmp_path / "kubeconfig-agent"
    kubeconfig.write_text("apiVersion: v1\n", encoding="utf-8")
    monkeypatch.setenv("DEPLOYOPS_KUBECONFIG", str(kubeconfig))
    monkeypatch.setenv("DEPLOYOPS_KUBE_SERVER", "https://192.168.49.2:8443")

    command = kubernetes_tools.kubectl_command(["get", "pods"])

    assert command == [
        "kubectl",
        "--kubeconfig",
        str(kubeconfig.resolve()),
        "--server",
        "https://192.168.49.2:8443",
        "get",
        "pods",
    ]


def test_kubectl_command_refuses_a_non_tls_api_server(monkeypatch):
    monkeypatch.delenv("DEPLOYOPS_KUBECONFIG", raising=False)
    monkeypatch.setenv("DEPLOYOPS_KUBE_SERVER", "http://192.168.49.2:8080")

    with pytest.raises(RuntimeError, match="https://"):
        kubernetes_tools.kubectl_command(["get", "pods"])
