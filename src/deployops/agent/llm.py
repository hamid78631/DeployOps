from __future__ import annotations

import os

from dotenv import load_dotenv
from langchain_groq import ChatGroq


DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"


def create_chat_model() -> ChatGroq:
    """Prépare le client LangChain qui appellera l'API Groq."""

    load_dotenv()

    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    model_name = (
        os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip()
        or DEFAULT_GROQ_MODEL
    )

    if not api_key or api_key == "key_":
        raise RuntimeError(
            "GROQ_API_KEY est absente ou contient encore la valeur factice "
            "du fichier .env.example."
        )

    return ChatGroq(
        model=model_name,
        api_key=api_key,
        temperature=0,
        model_kwargs={
            "max_completion_tokens": 4096,
            "include_reasoning": False,
        },
        reasoning_effort="low",
        max_retries=2,
        timeout=60,
    )
