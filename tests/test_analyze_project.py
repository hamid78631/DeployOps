from pathlib import Path

import pytest
from importlib import import_module

from deployops.schemas import AnalyzeProjectInput


analyzer = import_module("deployops.tools.analyze_project")


def create_sample_project(project_root: Path) -> Path:
    """Crée un petit projet Churn fictif pour les tests."""
    project_root.mkdir(parents=True)

    (project_root / "app.py").write_text(
        "from fastapi import FastAPI\n"
        "app = FastAPI()\n"
        "PORT = 8080\n",
        encoding="utf-8",
    )

    (project_root / "train.py").write_text(
        "print('training script')\n",
        encoding="utf-8",
    )

    requirements = project_root / "requirements-api.txt"
    requirements.write_text(
        "fastapi==0.115.0\n"
        "uvicorn>=0.30.0\n",
        encoding="utf-8",
    )

    data_dir = project_root / "data"
    data_dir.mkdir()
    (data_dir / "telco_churn.csv").write_text(
        "customer,churn\n1,yes\n",
        encoding="utf-8",
    )

    (project_root / "model.joblib").write_bytes(b"fake model")

    return project_root


def test_analyze_project_detects_churn_components(tmp_path, monkeypatch):
    """Vérifie la détection de l'API, du port et des fichiers Churn."""
    workspace = tmp_path / "deployops-workspaces"
    project = create_sample_project(workspace / "churn")
    monkeypatch.setattr(analyzer, "WORKSPACE_ROOT", workspace)

    result = analyzer.analyze_project(
        AnalyzeProjectInput(project_path=project)
    )

    assert len(result.applications) == 1

    app = result.applications[0]
    assert app.entrypoint == "app.py"
    assert app.framework == "FastAPI"
    assert app.port == 8080
    assert app.requirements_file == "requirements-api.txt"
    assert "fastapi" in app.dependencies

    assert result.training_scripts == ["train.py"]
    assert result.data_files == ["data/telco_churn.csv"]
    assert result.model_files == ["model.joblib"]
    assert result.frameworks == ["FastAPI"]
    assert "uvicorn" in result.dependencies


def test_analyze_project_refuses_folder_outside_workspace(
    tmp_path,
    monkeypatch,
):
    """Vérifie que l'analyse est limitée au dossier de travail DeployOps."""
    allowed_workspace = tmp_path / "allowed-workspace"
    outside_project = tmp_path / "outside-project"
    outside_project.mkdir()

    monkeypatch.setattr(analyzer, "WORKSPACE_ROOT", allowed_workspace)

    request = AnalyzeProjectInput(project_path=outside_project)

    with pytest.raises(ValueError, match="espace de travail"):
        analyzer.analyze_project(request)


def test_analyze_project_rejects_too_many_files(
    tmp_path,
    monkeypatch,
):
    """Vérifie que le nombre maximal de fichiers est respecté."""
    workspace = tmp_path / "deployops-workspaces"
    project = workspace / "large-project"
    project.mkdir(parents=True)

    for number in range(3):
        (project / f"file-{number}.txt").write_text(
            "content",
            encoding="utf-8",
        )

    monkeypatch.setattr(analyzer, "WORKSPACE_ROOT", workspace)
    monkeypatch.setattr(analyzer, "MAX_PROJECT_FILES", 2)

    request = AnalyzeProjectInput(project_path=project)

    with pytest.raises(ValueError, match="plus de 2 fichiers"):
        analyzer.analyze_project(request)