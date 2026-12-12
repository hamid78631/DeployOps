from __future__ import annotations

import hashlib
import mimetypes
import os
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath

from deployops.tools.audit_log import audited_tool

from dotenv import load_dotenv
from minio import Minio

from deployops.schemas import UploadToMinioInput, UploadedObjectInfo
from deployops.tools.extract_project import WORKSPACE_ROOT


def _safe_source_path(project_root: Path, relative_file: str) -> Path:
    """Valide un chemin relatif et vérifie qu'il reste dans le projet."""

    if not relative_file or "\x00" in relative_file:
        raise ValueError("Le chemin du fichier est invalide.")

    normalized = relative_file.replace("\\", "/")
    posix_path = PurePosixPath(normalized)
    windows_path = PureWindowsPath(normalized)

    if (
        posix_path.is_absolute()
        or windows_path.is_absolute()
        or windows_path.drive
        or any(part == ".." for part in posix_path.parts)
        or any(":" in part for part in posix_path.parts)
    ):
        raise ValueError(f"Chemin de fichier interdit : {relative_file}")

    candidate = project_root.joinpath(*posix_path.parts).resolve(strict=True)

    try:
        candidate.relative_to(project_root)
    except ValueError as exc:
        raise ValueError(
            f"Le fichier sort du dossier du projet : {relative_file}"
        ) from exc

    if not candidate.is_file():
        raise ValueError(f"Ce chemin ne désigne pas un fichier : {relative_file}")

    return candidate


def _sha256_file(path: Path) -> str:
    """Calcule l'empreinte SHA-256 du contenu d'un fichier."""

    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def _get_minio_client() -> Minio:
    """Construit un client MinIO à partir des variables d'environnement."""

    load_dotenv()

    endpoint = os.getenv("MINIO_ENDPOINT")
    access_key = os.getenv("MINIO_ROOT_USER")
    secret_key = os.getenv("MINIO_ROOT_PASSWORD")
    secure_value = os.getenv("MINIO_SECURE", "false").lower()

    if not endpoint or not access_key or not secret_key:
        raise RuntimeError(
            "Il manque MINIO_ENDPOINT, MINIO_ROOT_USER ou "
            "MINIO_ROOT_PASSWORD dans l'environnement."
        )

    secure = secure_value in {"1", "true", "yes"}

    return Minio(
        endpoint,
        access_key=access_key,
        secret_key=secret_key,
        secure=secure,
    )


@audited_tool
def upload_to_minio(
    request: UploadToMinioInput,
) -> list[UploadedObjectInfo]:
    """Envoie les fichiers validés dans le bucket autorisé de MinIO."""

    if not isinstance(request, UploadToMinioInput):
        request = UploadToMinioInput.model_validate(request)

    project_root = request.project_path.resolve()
    allowed_root = WORKSPACE_ROOT.resolve()

    if not project_root.is_relative_to(allowed_root):
        raise ValueError(
            "L'envoi est limité aux projets extraits dans l'espace "
            "de travail DeployOps."
        )

    client = _get_minio_client()

    if not client.bucket_exists(request.bucket):
        raise ValueError(
            f"Le bucket MinIO {request.bucket!r} n'existe pas."
        )

    date_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    uploaded: list[UploadedObjectInfo] = []

    for relative_file in dict.fromkeys(request.files):
        source = _safe_source_path(project_root, relative_file)
        file_hash = _sha256_file(source)
        relative_path = PurePosixPath(relative_file.replace("\\", "/"))

        object_name = (
            f"{date_prefix}/{file_hash}/{relative_path.as_posix()}"
        )
        content_type = (
            mimetypes.guess_type(source.name)[0]
            or "application/octet-stream"
        )

        result = client.fput_object(
            request.bucket,
            object_name,
            str(source),
            content_type=content_type,
            metadata={"sha256": file_hash},
        )

        uploaded.append(
            UploadedObjectInfo(
                source_file=relative_path.as_posix(),
                bucket=request.bucket,
                object_name=object_name,
                sha256=file_hash,
                etag=result.etag,
            )
        )

    return uploaded