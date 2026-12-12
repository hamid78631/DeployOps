from __future__ import annotations

import shutil
import stat
import tempfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from zipfile import BadZipFile, ZipFile

from deployops.tools.audit_log import audited_tool

from deployops.schemas import ExtractProjectInput


WORKSPACE_ROOT = Path(tempfile.gettempdir()) / "deployops-workspaces"

MAX_ARCHIVE_MEMBERS = 2_000
MAX_UNCOMPRESSED_BYTES = 512 * 1024 * 1024  # 512 Mio


class UnsafeArchiveError(ValueError):
    """Levée si le ZIP contient un chemin ou un fichier dangereux."""


def _get_safe_relative_path(member_name: str) -> Path:
    """Convertit un nom du ZIP en chemin relatif sûr."""

    if not member_name or "\x00" in member_name:
        raise UnsafeArchiveError("Le ZIP contient un nom de fichier invalide.")


    # Traite aussi les séparateurs Windows comme des séparateurs de chemin.
    normalized_name = member_name.replace("\\", "/")
    posix_path = PurePosixPath(normalized_name)
    windows_path = PureWindowsPath(normalized_name)

    if posix_path.is_absolute() or windows_path.is_absolute() or windows_path.drive:
        raise UnsafeArchiveError(
            f"Le ZIP contient un chemin absolu interdit : {member_name!r}"
        )

    if any(part in {"..", "."} for part in posix_path.parts):
        raise UnsafeArchiveError(
            f"Le ZIP tente de sortir du dossier de travail : {member_name!r}"
        )

    # Les deux-points peuvent notamment désigner un lecteur ou un flux Windows.
    if any(":" in part for part in posix_path.parts):
        raise UnsafeArchiveError(
            f"Le ZIP contient un nom de fichier interdit : {member_name!r}"
        )

    if not posix_path.parts:
        raise UnsafeArchiveError("Le ZIP contient un chemin vide.")

    return Path(*posix_path.parts)


def _reject_special_file(info) -> None:
    """Refuse les liens symboliques et les fichiers spéciaux du ZIP."""

    unix_mode = info.external_attr >> 16
    file_type = stat.S_IFMT(unix_mode)

    if stat.S_ISLNK(unix_mode):
        raise UnsafeArchiveError(
            f"Les liens symboliques sont interdits dans le ZIP : {info.filename!r}"
        )

    allowed_types = {0, stat.S_IFREG, stat.S_IFDIR}
    if file_type not in allowed_types:
        raise UnsafeArchiveError(
            f"Type de fichier interdit dans le ZIP : {info.filename!r}"
        )


@audited_tool
def extract_project(request: ExtractProjectInput) -> Path:
    """Extrait un ZIP vérifié dans un nouveau dossier de travail isolé.

    Le dossier créé est renvoyé. En cas d'erreur pendant l'extraction,
    le dossier incomplet est supprimé.
    """

    if not isinstance(request, ExtractProjectInput):
        request = ExtractProjectInput.model_validate(request)


    WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
    workspace = Path(
        tempfile.mkdtemp(prefix="project-", dir=WORKSPACE_ROOT)
    )

    try:
        with ZipFile(request.archive_path) as archive:
            members = archive.infolist()

            if len(members) > MAX_ARCHIVE_MEMBERS:
                raise UnsafeArchiveError(
                    f"Le ZIP contient trop d'éléments "
                    f"(maximum : {MAX_ARCHIVE_MEMBERS})."
                )

            total_size = sum(info.file_size for info in members)
            if total_size > MAX_UNCOMPRESSED_BYTES:
                raise UnsafeArchiveError(
                    "La taille décompressée du ZIP dépasse la limite autorisée."
                )

            seen_paths : set[str] = set()

            for info in members:
                _reject_special_file(info)
                relative_path = _get_safe_relative_path(info.filename)

                # Windows ne distingue généralement pas les majuscules
                # des minuscules dans les noms de fichiers.
                path_key = relative_path.as_posix().casefold()
                if path_key in seen_paths:
                    raise UnsafeArchiveError(
                        f"Le ZIP contient un chemin en double : {info.filename!r}"
                    )
                seen_paths.add(path_key)

                destination = workspace / relative_path

                # Vérification supplémentaire : la destination doit rester
                # à l'intérieur du dossier de travail créé par l'outil.
                try:
                    destination.resolve().relative_to(workspace.resolve())
                except ValueError as exc:
                    raise UnsafeArchiveError(
                        f"Chemin d'extraction hors du dossier de travail : "
                        f"{info.filename!r}"
                    ) from exc

                if info.is_dir():
                    destination.mkdir(parents=True, exist_ok=True)
                    continue

                destination.parent.mkdir(parents=True, exist_ok=True)

                # "xb" refuse d'écraser un fichier déjà extrait.
                bytes_written = 0
                with archive.open(info, "r") as source:
                    with destination.open("xb") as target:
                        while chunk := source.read(64 * 1024):
                            bytes_written += len(chunk)

                            if bytes_written > info.file_size:
                                raise UnsafeArchiveError(
                                    f"Taille incohérente dans le ZIP : "
                                    f"{info.filename!r}"
                                )

                            target.write(chunk)

                if bytes_written != info.file_size:
                    raise UnsafeArchiveError(
                        f"Fichier incomplet ou corrompu dans le ZIP : "
                        f"{info.filename!r}"
                    )

        return workspace

    except (BadZipFile, OSError, RuntimeError, UnsafeArchiveError):
        shutil.rmtree(workspace, ignore_errors=True)
        raise 