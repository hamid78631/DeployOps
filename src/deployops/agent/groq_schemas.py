from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class GroqArtifact(BaseModel):
    """Format minimal d'un fichier demandé à Groq."""

    model_config = ConfigDict(extra="forbid")

    relative_path: str = Field(
        description="Safe relative path of exactly one generated file."
    )
    content: str = Field(
        description=(
            "Complete contents of that file; never a path, placeholder, or empty string."
        )
    )


class GroqArtifacts(BaseModel):
    """Réponse structurée simplifiée pour la génération Groq."""

    model_config = ConfigDict(extra="forbid")

    files: list[GroqArtifact] = Field(
        min_length=1,
        max_length=30,
        description=(
            "Array of file objects. Every item must have relative_path and content."
        ),
    )
