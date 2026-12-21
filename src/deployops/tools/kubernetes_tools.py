from __future__ import annotations

import hashlib
import hmac
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from deployops.tools.audit_log import audited_tool

import yaml

from deployops.schemas import (
    ApplyAuthorization,
    CommandResult,
    ManifestInput,
    PodLogsInput,
    ResourceQueryInput,
    RolloutStatusInput,
)
from deployops.tools.extract_project import WORKSPACE_ROOT


NAMESPACE = "deployops-target"

# Aligné sur le Role deployops-agent (k8s/rbac.yaml) : pas de Secret, car
# l'agent n'a aucun droit dessus. On refuse ici, avant le dry-run, plutôt que
# de laisser le cluster répondre « Forbidden » au moment de l'apply.
ALLOWED_MANIFEST_KINDS = {
    "Deployment",
    "Service",
    "ConfigMap",
    "Job",
    "PersistentVolumeClaim",
}


def _validate_manifest(path: Path) -> Path:
    """Vérifie le manifeste, ses types de ressources et son namespace."""

    manifest = path.resolve(strict=True)
    workspace = WORKSPACE_ROOT.resolve()

    try:
        manifest.relative_to(workspace)
    except ValueError as exc:
        raise ValueError(
            "Le manifeste doit être dans l'espace de travail DeployOps."
        ) from exc

    if not manifest.is_file() or manifest.stat().st_size > 1_000_000:
        raise ValueError("Le manifeste est invalide ou dépasse 1 Mo.")

    try:
        documents = list(yaml.safe_load_all(manifest.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError("Le manifeste YAML ne peut pas être lu.") from exc

    documents = [document for document in documents if document is not None]

    if not documents or len(documents) > 50:
        raise ValueError("Le manifeste doit contenir entre 1 et 50 ressources.")

    for document in documents:
        if not isinstance(document, dict):
            raise ValueError("Chaque document YAML doit décrire une ressource.")

        if document.get("kind") not in ALLOWED_MANIFEST_KINDS:
            raise ValueError(
                f"Type de ressource interdit : {document.get('kind')!r}"
            )

        metadata = document.get("metadata")
        if not isinstance(metadata, dict):
            raise ValueError("Une ressource ne contient pas de métadonnées valides.")

        namespace = metadata.get("namespace")
        if namespace not in (None, NAMESPACE):
            raise ValueError(
                f"Namespace interdit : {namespace!r}. "
                f"Le namespace autorisé est {NAMESPACE!r}."
            )

    return manifest


def _manifest_digest(path: Path) -> str:
    """Calcule l'empreinte du manifeste à valider et à appliquer."""

    return hashlib.sha256(path.read_bytes()).hexdigest()


def kubectl_command(args: list[str]) -> list[str]:
    """Construit la commande kubectl avec l'identité de l'agent.

    Si `DEPLOYOPS_KUBECONFIG` est défini, kubectl utilise le kubeconfig du
    ServiceAccount `deployops-agent` : le RBAC de `k8s/rbac.yaml` s'applique.
    Sinon, kubectl garde l'identité de la personne qui lance l'agent.

    `DEPLOYOPS_KUBE_SERVER` remplace l'adresse de l'API écrite dans le
    kubeconfig. Dans le conteneur (phase 6), `127.0.0.1:<port>` désigne le
    conteneur lui-même : l'agent passe alors par le réseau Docker `minikube`
    (`https://192.168.49.2:8443`, adresse couverte par le certificat de l'API).
    """

    command = ["kubectl"]

    kubeconfig = os.getenv("DEPLOYOPS_KUBECONFIG", "").strip()
    if kubeconfig:
        path = Path(kubeconfig).expanduser().resolve()
        if not path.is_file():
            raise RuntimeError(
                f"DEPLOYOPS_KUBECONFIG désigne un fichier absent : {path}. "
                "Génère-le avec : uv run python -m deployops.tools.agent_kubeconfig"
            )
        command += ["--kubeconfig", str(path)]

    server = os.getenv("DEPLOYOPS_KUBE_SERVER", "").strip()
    if server:
        if not server.startswith("https://"):
            raise RuntimeError("DEPLOYOPS_KUBE_SERVER doit commencer par https://.")
        command += ["--server", server]

    return [*command, *args]


def _run_kubectl(args: list[str], timeout: int = 60) -> CommandResult:
    """Lance kubectl avec des arguments internes et un délai maximum."""

    try:
        result = subprocess.run(
            kubectl_command(args),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("kubectl est introuvable.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("La commande kubectl a dépassé son délai.") from exc

    return CommandResult(
        command="kubectl",
        returncode=result.returncode,
        stdout=result.stdout,
        stderr=result.stderr,
    )


@audited_tool
def kubectl_dry_run(request: ManifestInput) -> CommandResult:
    """Demande au serveur Kubernetes de valider sans appliquer."""

    if not isinstance(request, ManifestInput):
        request = ManifestInput.model_validate(request)

    manifest = _validate_manifest(request.manifest_path)

    return _run_kubectl(
        [
            "apply",
            "--dry-run=server",
            "--namespace",
            NAMESPACE,
            "--filename",
            str(manifest),
        ],
        timeout=120,
    )


@audited_tool
def kubectl_apply(
    request: ManifestInput,
    authorization: ApplyAuthorization,
) -> CommandResult:
    """Applique le manifeste après dry-run et approbation humaine."""

    if not isinstance(request, ManifestInput):
        request = ManifestInput.model_validate(request)

    if not isinstance(authorization, ApplyAuthorization):
        raise PermissionError("Autorisation humaine manquante.")

    if not authorization.dry_run_passed or not authorization.approved_by_human:
        raise PermissionError(
            "Le dry-run doit réussir et un humain doit approuver le plan."
        )

    manifest = _validate_manifest(request.manifest_path)
    current_digest = _manifest_digest(manifest)

    if not hmac.compare_digest(
        authorization.manifest_sha256,
        current_digest,
    ):
        raise PermissionError(
            "Le manifeste a changé depuis sa validation humaine."
        )

    return _run_kubectl(
        [
            "apply",
            "--namespace",
            NAMESPACE,
            "--filename",
            str(manifest),
        ],
        timeout=120,
    )


@audited_tool
def kubectl_get(request: ResourceQueryInput) -> CommandResult:
    """Consulte les ressources autorisées dans deployops-target."""

    if not isinstance(request, ResourceQueryInput):
        request = ResourceQueryInput.model_validate(request)

    args = ["get", request.resource]

    if request.name:
        args.append(request.name)

    args.extend(["--namespace", NAMESPACE, "--output", "wide"])
    return _run_kubectl(args)


@audited_tool
def kubectl_describe(request: ResourceQueryInput) -> CommandResult:
    """Affiche la description détaillée d'une ressource autorisée."""

    if not isinstance(request, ResourceQueryInput):
        request = ResourceQueryInput.model_validate(request)

    if not request.name:
        raise ValueError("Un nom de ressource est requis pour describe.")

    return _run_kubectl(
        [
            "describe",
            request.resource,
            request.name,
            "--namespace",
            NAMESPACE,
        ]
    )


@audited_tool
def kubectl_logs(request: PodLogsInput) -> CommandResult:
    """Lit les dernières lignes de logs d'un Pod autorisé."""

    if not isinstance(request, PodLogsInput):
        request = PodLogsInput.model_validate(request)

    args = [
        "logs",
        request.pod_name,
        "--namespace",
        NAMESPACE,
        "--tail",
        str(request.tail_lines),
    ]

    if request.container:
        args.extend(["--container", request.container])

    return _run_kubectl(args)


@audited_tool
def kubectl_rollout_status(request: RolloutStatusInput) -> CommandResult:
    """Suit l'état du déploiement d'un Deployment."""

    if not isinstance(request, RolloutStatusInput):
        request = RolloutStatusInput.model_validate(request)

    return _run_kubectl(
        [
            "rollout",
            "status",
            f"deployment/{request.deployment_name}",
            "--namespace",
            NAMESPACE,
            f"--timeout={request.timeout_seconds}s",
        ],
        timeout=request.timeout_seconds + 10,
    )