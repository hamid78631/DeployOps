import importlib
from unittest.mock import Mock

import pytest


llm_module = importlib.import_module("deployops.agent.llm")


def test_create_chat_model_requires_api_key(monkeypatch):
    monkeypatch.setattr(llm_module, "load_dotenv", lambda: None)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        llm_module.create_chat_model()


def test_create_chat_model_uses_free_model_by_default(monkeypatch):
    monkeypatch.setattr(llm_module, "load_dotenv", lambda: None)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.delenv("GROQ_MODEL", raising=False)

    fake_chat_groq = Mock(return_value="fake-chat-model")
    monkeypatch.setattr(llm_module, "ChatGroq", fake_chat_groq)

    result = llm_module.create_chat_model()

    assert result == "fake-chat-model"
    fake_chat_groq.assert_called_once_with(
        model="openai/gpt-oss-20b",
        api_key="test-key",
        temperature=0,
        model_kwargs={
            "max_completion_tokens": 4096,
            "include_reasoning": False,
        },
        reasoning_effort="low",
        max_retries=2,
        timeout=60,
    )


def test_create_chat_model_uses_model_from_environment(monkeypatch):
    monkeypatch.setattr(llm_module, "load_dotenv", lambda: None)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")

    fake_chat_groq = Mock(return_value="fake-chat-model")
    monkeypatch.setattr(llm_module, "ChatGroq", fake_chat_groq)

    llm_module.create_chat_model()

    assert fake_chat_groq.call_args.kwargs["model"] == "openai/gpt-oss-20b"
