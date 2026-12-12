import importlib
import json
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError


audit_module = importlib.import_module("deployops.tools.audit_log")


class FakeMinio:
    """Faux client MinIO qui mémorise les écritures au lieu d'appeler MinIO."""

    def __init__(self, bucket_exists: bool = True, put_error: Exception | None = None):
        self.has_bucket = bucket_exists
        self.put_error = put_error
        self.put_calls: list[dict[str, object]] = []

    def bucket_exists(self, bucket_name: str) -> bool:
        return self.has_bucket

    def put_object(
        self,
        bucket_name: str,
        object_name: str,
        data,
        length: int,
        content_type: str,
    ) -> None:
        if self.put_error is not None:
            raise self.put_error

        self.put_calls.append(
            {
                "bucket": bucket_name,
                "object_name": object_name,
                "payload": data.read(),
                "length": length,
                "content_type": content_type,
            }
        )


def test_audit_log_writes_json_to_audit_bucket(monkeypatch):
    fake_minio = FakeMinio()
    monkeypatch.setattr(
        audit_module,
        "_get_minio_client",
        lambda: fake_minio,
    )

    object_name = audit_module.audit_log(
        {
            "action": "kubectl.dry_run",
            "reason": "Valider les manifests avant application",
            "outcome": "success",
            "details": {"namespace": "deployops-target"},
        }
    )

    assert object_name.startswith(datetime.now(timezone.utc).strftime("%Y/%m/%d/"))
    assert len(fake_minio.put_calls) == 1

    saved_object = fake_minio.put_calls[0]
    assert saved_object["bucket"] == "audit"
    assert saved_object["object_name"] == object_name
    assert saved_object["content_type"] == "application/json"
    assert saved_object["length"] == len(saved_object["payload"])

    record = json.loads(saved_object["payload"])
    assert record["actor"] == "deployops-agent"
    assert record["action"] == "kubectl.dry_run"
    assert record["reason"] == "Valider les manifests avant application"
    assert record["outcome"] == "success"
    assert record["details"]["namespace"] == "deployops-target"
    assert datetime.fromisoformat(record["timestamp"]).tzinfo is not None


def test_audit_log_redacts_sensitive_details(monkeypatch):
    fake_minio = FakeMinio()
    monkeypatch.setattr(
        audit_module,
        "_get_minio_client",
        lambda: fake_minio,
    )

    audit_module.audit_log(
        {
            "action": "minio.upload",
            "reason": "Tracer un test de masquage",
            "outcome": "success",
            "details": {
                "api_token": "do-not-store",
                "nested": {
                    "MINIO_ROOT_PASSWORD": "also-do-not-store",
                    "namespace": "deployops-target",
                },
            },
        }
    )

    record = json.loads(fake_minio.put_calls[0]["payload"])
    assert record["details"]["api_token"] == "[REDACTED]"
    assert record["details"]["nested"]["MINIO_ROOT_PASSWORD"] == "[REDACTED]"
    assert record["details"]["nested"]["namespace"] == "deployops-target"
    assert "do-not-store" not in fake_minio.put_calls[0]["payload"].decode("utf-8")


def test_audit_log_fails_if_audit_bucket_is_missing(monkeypatch):
    fake_minio = FakeMinio(bucket_exists=False)
    monkeypatch.setattr(
        audit_module,
        "_get_minio_client",
        lambda: fake_minio,
    )

    with pytest.raises(RuntimeError, match="bucket MinIO 'audit' n'existe pas"):
        audit_module.audit_log(
            {
                "action": "docker.build",
                "reason": "Tracer une construction d'image",
                "outcome": "success",
            }
        )

    assert fake_minio.put_calls == []


def test_audit_log_rejects_invalid_event():
    with pytest.raises(ValidationError):
        audit_module.AuditLogInput.model_validate(
            {
                "action": "kubectl.apply",
                "reason": "ok",
                "outcome": "unknown",
            }
        )


def test_audit_log_propagates_minio_write_error(monkeypatch):
    fake_minio = FakeMinio(put_error=OSError("MinIO indisponible"))
    monkeypatch.setattr(
        audit_module,
        "_get_minio_client",
        lambda: fake_minio,
    )

    with pytest.raises(OSError, match="MinIO indisponible"):
        audit_module.audit_log(
            {
                "action": "docker.build",
                "reason": "Tracer l'échec de construction",
                "outcome": "failure",
            }
        )
def test_audited_tool_records_start_and_success(monkeypatch):
    fake_minio = FakeMinio()
    monkeypatch.setattr(
        audit_module,
        "_get_minio_client",
        lambda: fake_minio,
    )

    @audit_module.audited_tool
    def sample_tool(request: dict) -> str:
        return "ok"

    result = sample_tool({"namespace": "deployops-target"})

    assert result == "ok"

    records = [
        json.loads(call["payload"])
        for call in fake_minio.put_calls
    ]

    assert [record["outcome"] for record in records] == [
        "started",
        "success",
    ]
    assert all(
        record["action"].endswith(".sample_tool")
        for record in records
    )


def test_audited_tool_records_blocked_failure(monkeypatch):
    fake_minio = FakeMinio()
    monkeypatch.setattr(
        audit_module,
        "_get_minio_client",
        lambda: fake_minio,
    )

    @audit_module.audited_tool
    def blocked_tool() -> None:
        raise PermissionError("Approbation humaine requise")

    with pytest.raises(
        PermissionError,
        match="Approbation humaine requise",
    ):
        blocked_tool()

    records = [
        json.loads(call["payload"])
        for call in fake_minio.put_calls
    ]

    assert [record["outcome"] for record in records] == [
        "started",
        "blocked",
    ]