import stat
from zipfile import ZipFile, ZipInfo

import pytest

from deployops.schemas import ExtractProjectInput
from deployops.tools.extract_project import (
    UnsafeArchiveError,
    extract_project,
)


def create_zip(zip_path, members):
    """Crée un ZIP de test à partir d'une liste de noms et de contenus."""
    with ZipFile(zip_path, "w") as archive:
        for name, content in members:
            archive.writestr(name, content)


def test_extract_project_extracts_a_normal_zip(tmp_path):
    """Vérifie qu'un fichier normal est extrait dans le dossier créé."""
    zip_path = tmp_path / "project.zip"
    create_zip(zip_path, [("src/app.py", "print('hello')")])

    request = ExtractProjectInput(archive_path=zip_path)
    extracted_dir = extract_project(request)

    extracted_file = extracted_dir / "src" / "app.py"
    assert extracted_file.read_text(encoding="utf-8") == "print('hello')"


def test_extract_project_rejects_parent_directory_path(tmp_path):
    """Vérifie qu'un chemin ../ dans le ZIP est refusé."""
    zip_path = tmp_path / "malicious.zip"
    create_zip(zip_path, [("../outside.txt", "should not be extracted")])

    request = ExtractProjectInput(archive_path=zip_path)

    with pytest.raises(UnsafeArchiveError, match="sortir"):
        extract_project(request)


def test_extract_project_rejects_absolute_path(tmp_path):
    """Vérifie qu'un chemin absolu dans le ZIP est refusé."""
    zip_path = tmp_path / "absolute.zip"
    create_zip(zip_path, [("/outside.txt", "should not be extracted")])

    request = ExtractProjectInput(archive_path=zip_path)

    with pytest.raises(UnsafeArchiveError, match="absolu"):
        extract_project(request)


def test_extract_project_rejects_symbolic_link(tmp_path):
    """Vérifie qu'un lien symbolique dans le ZIP est refusé."""
    zip_path = tmp_path / "symlink.zip"

    link_info = ZipInfo("outside-link")
    link_info.create_system = 3
    link_info.external_attr = (stat.S_IFLNK | 0o777) << 16

    with ZipFile(zip_path, "w") as archive:
        archive.writestr(link_info, "outside.txt")

    request = ExtractProjectInput(archive_path=zip_path)

    with pytest.raises(UnsafeArchiveError, match="liens symboliques"):
        extract_project(request)