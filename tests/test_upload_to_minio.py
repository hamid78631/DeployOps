from hashlib import sha256
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from deployops.schemas import UploadToMinioInput


uploader = import_module("deployops.tools.upload_to_minio")


def test_upload_to_minio_sends_file_to_bucket(tmp_path, monkeypatch):
    """Vérifie l'envoi simulé d'un fichier valide."""
    workspace = tmp_path / "workspaces"
    project = workspace / "churn"
    data_dir = project / "data"
    data_dir.mkdir(parents=True)

    file_content = b"customer,churn\n1,yes\n"
    source_file = data_dir / "clients.csv"
    source_file.write_bytes(file_content)

    monkeypatch.setattr(uploader, "WORKSPACE_ROOT", workspace)

    fake_client = Mock()
    fake_client.bucket_exists.return_value = True
    fake_client.fput_object.return_value = SimpleNamespace(etag="fake-etag")
    monkeypatch.setattr(uploader, "_get_minio_client", lambda: fake_client)

    request = UploadToMinioInput(
        project_path=project,
        bucket="datasets",
        files=["data/clients.csv"],
    )

    results = uploader.upload_to_minio(request)

    expected_hash = sha256(file_content).hexdigest()

    assert len(results) == 1
    assert results[0].bucket == "datasets"
    assert results[0].source_file == "data/clients.csv"
    assert results[0].sha256 == expected_hash
    assert results[0].etag == "fake-etag"

    uploaded_object_name = fake_client.fput_object.call_args.args[1]
    assert expected_hash in uploaded_object_name
    assert uploaded_object_name.endswith("data/clients.csv")


def test_upload_to_minio_rejects_path_traversal(tmp_path, monkeypatch):
    """Vérifie qu'un chemin qui sort du projet est refusé."""
    workspace = tmp_path / "workspaces"
    project = workspace / "churn"
    project.mkdir(parents=True)

    monkeypatch.setattr(uploader, "WORKSPACE_ROOT", workspace)

    fake_client = Mock()
    fake_client.bucket_exists.return_value = True
    monkeypatch.setattr(uploader, "_get_minio_client", lambda: fake_client)

    request = UploadToMinioInput(
        project_path=project,
        bucket="datasets",
        files=["../secret.csv"],
    )

    with pytest.raises(ValueError, match="interdit"):
        uploader.upload_to_minio(request)


def test_upload_to_minio_rejects_missing_bucket(tmp_path, monkeypatch):
    """Vérifie que l'outil refuse un bucket qui n'existe pas."""
    workspace = tmp_path / "workspaces"
    project = workspace / "churn"
    project.mkdir(parents=True)

    monkeypatch.setattr(uploader, "WORKSPACE_ROOT", workspace)

    fake_client = Mock()
    fake_client.bucket_exists.return_value = False
    monkeypatch.setattr(uploader, "_get_minio_client", lambda: fake_client)

    request = UploadToMinioInput(
        project_path=project,
        bucket="models",
        files=["model.joblib"],
    )

    with pytest.raises(ValueError, match="n'existe pas"):
        uploader.upload_to_minio(request)


def test_upload_input_refuses_unapproved_bucket(tmp_path):
    """Vérifie que Pydantic n'accepte que datasets ou models."""
    project = tmp_path / "churn"
    project.mkdir()

    with pytest.raises(ValidationError):
        UploadToMinioInput(
            project_path=project,
            bucket="default",
            files=["data/clients.csv"],
        )