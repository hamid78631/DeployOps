from pathlib import Path

from pydantic import BaseModel, ConfigDict, field_validator


class ExtractProjectInput(BaseModel):
    """Entrée validée pour l'outil d'extraction d'un projet ZIP."""

    model_config = ConfigDict(extra="forbid")

    archive_path: Path

    @field_validator("archive_path")
    @classmethod
    def archive_must_be_an_existing_zip(cls, value: Path) -> Path:
        path = value.expanduser()

        if path.suffix.lower() != ".zip":
            raise ValueError("Le fichier fourni doit avoir l'extension .zip.")

        if not path.exists():
            raise ValueError("Le fichier ZIP n'existe pas.")

        if not path.is_file():
            raise ValueError("Le chemin fourni ne désigne pas un fichier.")

        return path.resolve()