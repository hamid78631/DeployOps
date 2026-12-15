from __future__ import annotations

import pytest

from deployops.tools import kubernetes_tools
from deployops.tools.agent_kubeconfig import build_kubeconfig


def test_build_kubeconfig_uses_only_the_service_account_token() -> None:
    config = build_kubeconfig("https://127.0.0.1:6443", "Q0EtREFUQQ==", "jeton")

    assert config["current-context"] == "deployops-agent"
    assert config["users"] == [{"name": "deployops-agent", "user": {"token": "jeton"}}]
    context = config["contexts"][0]["context"]
    assert context["namespace"] == "deployops-target"
    # Aucun certificat client administrateur ne doit être recopié.
    assert "client-certificate-data" not in str(config)
    assert "client-key-data" not in str(config)


def test_build_kubeconfig_rejects_missing_token() -> None:
    with pytest.raises(ValueError):
        build_kubeconfig("https://127.0.0.1:6443", "Q0EtREFUQQ==", "")


def test_kubectl_command_keeps_default_identity_without_variable(monkeypatch) -> None:
    monkeypatch.delenv("DEPLOYOPS_KUBECONFIG", raising=False)

    assert kubernetes_tools.kubectl_command(["get", "pods"]) == ["kubectl", "get", "pods"]


def test_kubectl_command_uses_agent_kubeconfig(monkeypatch, tmp_path) -> None:
    kubeconfig = tmp_path / "kubeconfig-agent"
    kubeconfig.write_text("apiVersion: v1\n", encoding="utf-8")
    monkeypatch.setenv("DEPLOYOPS_KUBECONFIG", str(kubeconfig))

    command = kubernetes_tools.kubectl_command(["get", "pods"])

    assert command == ["kubectl", "--kubeconfig", str(kubeconfig.resolve()), "get", "pods"]


def test_kubectl_command_refuses_missing_kubeconfig(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("DEPLOYOPS_KUBECONFIG", str(tmp_path / "absent"))

    with pytest.raises(RuntimeError, match="agent_kubeconfig"):
        kubernetes_tools.kubectl_command(["get", "pods"])
