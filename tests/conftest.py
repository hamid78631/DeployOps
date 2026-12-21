import importlib

import pytest


audit_module = importlib.import_module("deployops.tools.audit_log")


class FakeAuditMinio:
    """Faux serveur MinIO utilisé seulement pendant les tests."""

    def bucket_exists(self, bucket_name: str) -> bool:
        return bucket_name == "audit"

    def put_object(
        self,
        bucket_name: str,
        object_name: str,
        data,
        length: int,
        content_type: str,
    ) -> None:
        data.read()


@pytest.fixture(autouse=True)
def use_fake_minio_for_tool_audit(monkeypatch):
    fake_client = FakeAuditMinio()
    monkeypatch.setattr(
        audit_module,
        "_get_minio_client",
        lambda: fake_client,
    )

@pytest.fixture(autouse=True)
def run_tools_in_host_mode_by_default(monkeypatch):
    """Les tests ne dépendent pas des variables du conteneur (phase 6)."""
    monkeypatch.delenv("DEPLOYOPS_RUNTIME", raising=False)
    monkeypatch.delenv("DEPLOYOPS_KUBE_SERVER", raising=False)
