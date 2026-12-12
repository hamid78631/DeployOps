from __future__ import annotations

import os
import re
from pathlib import Path
from deployops.tools.audit_log import audited_tool

from deployops.schemas import (
    AnalyzeProjectInput,
    ApplicationInfo,
    ProjectAnalysis,
)
from deployops.tools.extract_project import WORKSPACE_ROOT


MAX_PROJECT_FILES = 5_000
MAX_TEXT_FILE_BYTES = 1_000_000

IGNORED_DIRECTORIES = {
    ".git",
    ".venv",
    "__pycache__",
    "node_modules",
}

ENTRYPOINT_NAMES = {
    "app.py",
    "api.py",
    "main.py",
    "server.py",
    "web.py",
    "streamlit_app.py",
}

TRAINING_NAMES = {
    "train.py",
    "training.py",
    "train_model.py",
}

DATA_EXTENSIONS = {
    ".csv",
    ".tsv",
    ".parquet",
    ".json",
    ".jsonl",
    ".xlsx",
}

MODEL_EXTENSIONS = {
    ".joblib",
    ".pkl",
    ".pickle",
    ".onnx",
    ".pt",
    ".pth",
    ".h5",
    ".keras",
}

FRAMEWORK_MARKERS = {
    "FastAPI": ("fastapi",),
    "Flask": ("flask",),
    "Django": ("django",),
    "Streamlit": ("streamlit",),
    "Gradio": ("gradio",),
}

DEFAULT_PORTS = {
    "FastAPI": 8000,
    "Flask": 5000,
    "Django": 8000,
    "Streamlit": 8501,
    "Gradio": 7860,
}

PORT_PATTERN = re.compile(
    r"\bport\s*=\s*[\"']?(\d{1,5})",
    flags=re.IGNORECASE,
)


def _relative_path(path: Path, project_root: Path) -> str:
    """Retourne un chemin relatif au projet, au format portable."""

    return path.relative_to(project_root).as_posix()


def _list_project_files(project_root: Path) -> list[Path]:
    """Liste les fichiers du projet sans parcourir les dossiers exclus."""

    files: list[Path] = []

    for current_dir, directory_names, file_names in os.walk(
        project_root,
        followlinks=False,
    ):
        current_path = Path(current_dir)

        directory_names[:] = [
            name
            for name in directory_names
            if name not in IGNORED_DIRECTORIES
            and not (current_path / name).is_symlink()
        ]

        for file_name in file_names:
            file_path = current_path / file_name

            if file_path.is_symlink():
                continue

            files.append(file_path)

            if len(files) > MAX_PROJECT_FILES:
                raise ValueError(
                    f"Le projet contient plus de {MAX_PROJECT_FILES} fichiers "
                    "à analyser."
                )

    return sorted(files)


def _read_text(path: Path) -> str:
    """Lit un petit fichier texte sans l'exécuter."""

    try:
        if path.stat().st_size > MAX_TEXT_FILE_BYTES:
            return ""

        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def _parse_requirements(path: Path) -> set[str]:
    """Extrait les noms de bibliothèques d'un fichier requirements."""

    dependencies: set[str] = set()

    for line in _read_text(path).splitlines():
        line = line.strip()

        if not line or line.startswith("#") or line.startswith("-"):
            continue

        if line.startswith(("http://", "https://", "git+")):
            continue

        match = re.match(r"([A-Za-z0-9][A-Za-z0-9_.-]*)", line)
        if match:
            package_name = match.group(1)
            normalized_name = (
                package_name.lower()
                .replace("_", "-")
                .replace(".", "-")
            )
            dependencies.add(normalized_name)

    return dependencies


def _detect_framework(source: str, dependencies: set[str]) -> list[str]:
    """Détecte quelques frameworks web à partir du code et des dépendances."""

    source_lower = source.lower()
    detected: list[str] = []

    for framework, markers in FRAMEWORK_MARKERS.items():
        if any(marker in source_lower for marker in markers):
            detected.append(framework)
            continue

        if any(marker in dependencies for marker in markers):
            detected.append(framework)

    return detected


def _detect_port(source: str, framework: str) -> int | None:
    """Cherche un port déclaré dans le code, sinon utilise le port courant du framework."""

    match = PORT_PATTERN.search(source)

    if match:
        port = int(match.group(1))
        if 1 <= port <= 65535:
            return port

    return DEFAULT_PORTS.get(framework)


def _select_requirements_file(
    entrypoint: Path,
    project_root: Path,
    requirements_files: list[Path],
) -> Path | None:
    """Choisit le fichier requirements le plus proche de l'application."""

    preferred_names = (
        "requirements-api.txt",
        "requirements.txt",
        "requirements.txt",
    )

    candidates = [
        entrypoint.parent / name
        for name in preferred_names
    ]

    candidates.extend(
        project_root / name
        for name in preferred_names
    )

    available_requirements = set(requirements_files)

    for candidate in candidates:
        if candidate in available_requirements:
            return candidate

    return None

@audited_tool
def analyze_project(request: AnalyzeProjectInput) -> ProjectAnalysis:
    """Analyse la structure et les fichiers d'un projet sans exécuter son code."""

    if not isinstance(request, AnalyzeProjectInput):
        request = AnalyzeProjectInput.model_validate(request)

    project_root = request.project_path.resolve()
    allowed_root = WORKSPACE_ROOT.resolve()

    if not project_root.is_relative_to(allowed_root):
        raise ValueError(
            "L'analyse est limitée aux projets extraits dans l'espace de travail DeployOps."
        )

    files = _list_project_files(project_root)

    requirements_files = [
        path
        for path in files
        if path.name.lower().startswith("requirements")
        and path.suffix.lower() == ".txt"
    ]

    all_dependencies: set[str] = set()
    for requirements_file in requirements_files:
        all_dependencies.update(_parse_requirements(requirements_file))

    python_files = [path for path in files if path.suffix.lower() == ".py"]

    applications: list[ApplicationInfo] = []
    training_scripts: list[str] = []

    for python_file in python_files:
        relative_name = _relative_path(python_file, project_root)
        source = _read_text(python_file)

        if python_file.name.lower() in TRAINING_NAMES:
            training_scripts.append(relative_name)

        requirements_file = _select_requirements_file(
            python_file,
            project_root,
            requirements_files,
        )
        app_dependencies = (
            _parse_requirements(requirements_file)
            if requirements_file
            else set()
        )

        source_frameworks = _detect_framework(source, set())
        is_known_entrypoint = python_file.name.lower() in ENTRYPOINT_NAMES

        if not source_frameworks and not is_known_entrypoint:
            continue

        frameworks = source_frameworks or _detect_framework(
            "",
            app_dependencies,
        )
        framework = frameworks[0] if frameworks else "Unknown"

        applications.append(
            ApplicationInfo(
                name=python_file.stem,
                entrypoint=relative_name,
                framework=framework,
                port=_detect_port(source, framework),
                requirements_file=(
                    _relative_path(requirements_file, project_root)
                    if requirements_file
                    else None
                ),
                dependencies=sorted(app_dependencies),
            )
        )

    data_files = [
        _relative_path(path, project_root)
        for path in files
        if path.suffix.lower() in DATA_EXTENSIONS
    ]

    model_files = [
        _relative_path(path, project_root)
        for path in files
        if path.suffix.lower() in MODEL_EXTENSIONS
    ]

    frameworks = sorted(
        {application.framework for application in applications}
        - {"Unknown"}
    )

    return ProjectAnalysis(
        applications=applications,
        training_scripts=sorted(set(training_scripts)),
        data_files=sorted(data_files),
        model_files=sorted(model_files),
        requirements_files=sorted(
            _relative_path(path, project_root)
            for path in requirements_files
        ),
        dependencies=sorted(all_dependencies),
        frameworks=frameworks,
    )