from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from datetime import datetime, timezone
from functools import wraps
from io import BytesIO
from pathlib import Path
from typing import Any, Literal, TypeVar, cast
from uuid import uuid4

from dotenv import load_dotenv
from minio import Minio
from pydantic import BaseModel, Field


AUDIT_BUCKET = "audit"
AUDIT_ACTOR = "deployops-agent"
_SENSITIVE_KEY_PARTS = (
    "password",
    "secret",
    "token",
    "apikey",
    "accesskey",
    "credential",
)


class AuditLogInput(BaseModel):
    """Informations structurées pour tracer une action de l'agent."""

    action: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=3, max_length=500)
    outcome: Literal["started", "success", "failure", "blocked"]
    details: dict[str, Any] = Field(default_factory=dict)


def _get_minio_client() -> Minio:
    """Construit le client MinIO avec les variables du projet."""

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

    return Minio(
        endpoint,
        access_key=access_key,
        secret_key=secret_key,
        secure=secure_value in {"1", "true", "yes"},
    )


def _redact_sensitive_values(value: Any) -> Any:
    """Masque récursivement les champs dont le nom évoque un secret."""

    if isinstance(value, dict):
        safe_details: dict[str, Any] = {}

        for key, item in value.items():
            normalized_key = re.sub(r"[^a-z0-9]", "", str(key).lower())

            if any(part in normalized_key for part in _SENSITIVE_KEY_PARTS):
                safe_details[str(key)] = "[REDACTED]"
            else:
                safe_details[str(key)] = _redact_sensitive_values(item)

        return safe_details

    if isinstance(value, list):
        return [_redact_sensitive_values(item) for item in value]

    return value


def _audit_safe_value(value: Any) -> Any:
    """Convertit les arguments d'un outil en données enregistrables en JSON."""

    if isinstance(value, BaseModel):
        return _audit_safe_value(value.model_dump(mode="json"))

    if isinstance(value, Path):
        return value.as_posix()

    if isinstance(value, dict):
        return {
            str(key): _audit_safe_value(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [_audit_safe_value(item) for item in value]

    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    return {"type": type(value).__name__}


def audit_log(request: AuditLogInput | dict[str, Any]) -> str:
    """Écrit un événement JSON unique dans le bucket MinIO `audit`."""

    if not isinstance(request, AuditLogInput):
        request = AuditLogInput.model_validate(request)

    client = _get_minio_client()

    if not client.bucket_exists(AUDIT_BUCKET):
        raise RuntimeError(
            f"Le bucket MinIO {AUDIT_BUCKET!r} n'existe pas."
        )

    timestamp = datetime.now(timezone.utc)
    event_id = str(uuid4())
    object_name = (
        f"{timestamp:%Y/%m/%d}/{timestamp:%H%M%S}-"
        f"{event_id}.json"
    )

    record = {
        "event_id": event_id,
        "timestamp": timestamp.isoformat(),
        "actor": AUDIT_ACTOR,
        "action": request.action,
        "reason": request.reason,
        "outcome": request.outcome,
        "details": _redact_sensitive_values(request.details),
    }

    payload = json.dumps(
        record,
        ensure_ascii=False,
        sort_keys=True,
    ).encode("utf-8")

    client.put_object(
        AUDIT_BUCKET,
        object_name,
        BytesIO(payload),
        length=len(payload),
        content_type="application/json",
    )

    return object_name


F = TypeVar("F", bound=Callable[..., Any])


def audited_tool(function: F) -> F:
    """Trace le début et le résultat de chaque appel d'un outil."""

    action = f"{function.__module__}.{function.__name__}"
    reason = f"Exécution de l'outil {action} dans le workflow DeployOps."

    @wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        details = _redact_sensitive_values(
            {
                "args": _audit_safe_value(args),
                "kwargs": _audit_safe_value(kwargs),
            }
        )

        # Si l'audit ne peut pas enregistrer le début, l'action ne démarre pas.
        audit_log(
            AuditLogInput(
                action=action,
                reason=reason,
                outcome="started",
                details=details,
            )
        )

        try:
            result = function(*args, **kwargs)
        except Exception as operation_error:
            outcome = (
                "blocked"
                if isinstance(operation_error, (PermissionError, ValueError))
                else "failure"
            )

            try:
                audit_log(
                    AuditLogInput(
                        action=action,
                        reason=reason,
                        outcome=outcome,
                        details={
                            **details,
                            "error_type": type(operation_error).__name__,
                        },
                    )
                )
            except Exception as audit_error:
                operation_error.add_note(
                    "L'événement final de l'échec n'a pas pu être écrit "
                    f"dans MinIO : {audit_error!r}"
                )

            raise

        audit_log(
            AuditLogInput(
                action=action,
                reason=reason,
                outcome="success",
                details={
                    **details,
                    "result_type": type(result).__name__,
                },
            )
        )

        return result

    return cast(F, wrapper)