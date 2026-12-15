"""Génère le kubeconfig de l'agent, lié au ServiceAccount `deployops-agent`.

Sans ce fichier, l'agent utiliserait l'identité administrateur de la personne
qui le lance, et le RBAC de `k8s/rbac.yaml` ne s'appliquerait pas.

Usage (cluster démarré, depuis la racine du dépôt) :

    uv run python -m deployops.tools.agent_kubeconfig

Puis dans `.env` : DEPLOYOPS_KUBECONFIG=kubeconfig-agent
Le jeton expire (8 h par défaut) : relancer la commande pour le renouveler.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import yaml

SERVICE_ACCOUNT = "deployops-agent"
SERVICE_ACCOUNT_NAMESPACE = "deployops-system"
TARGET_NAMESPACE = "deployops-target"
DEFAULT_OUTPUT = Path("kubeconfig-agent")  # ignoré par Git (motif kubeconfig*)


def _kubectl(args: list[str]) -> str:
    """Lance kubectl avec l'identité administrateur courante."""

    result = subprocess.run(
        ["kubectl", *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "kubectl a échoué.")
    return result.stdout.strip()


def build_kubeconfig(server: str, ca_data: str, token: str) -> dict[str, Any]:
    """Construit un kubeconfig qui ne contient que le jeton du ServiceAccount."""

    if not server or not ca_data or not token:
        raise ValueError("Serveur, certificat et jeton sont obligatoires.")

    return {
        "apiVersion": "v1",
        "kind": "Config",
        "clusters": [
            {
                "name": "deployops",
                "cluster": {
                    "server": server,
                    "certificate-authority-data": ca_data,
                },
            }
        ],
        "users": [{"name": SERVICE_ACCOUNT, "user": {"token": token}}],
        "contexts": [
            {
                "name": SERVICE_ACCOUNT,
                "context": {
                    "cluster": "deployops",
                    "user": SERVICE_ACCOUNT,
                    "namespace": TARGET_NAMESPACE,
                },
            }
        ],
        "current-context": SERVICE_ACCOUNT,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--duration", default="8h", help="Durée de vie du jeton.")
    args = parser.parse_args(argv)

    # Adresse du cluster et certificat de l'autorité, lus dans le contexte admin.
    current = json.loads(
        _kubectl(["config", "view", "--minify", "--flatten", "--output", "json"])
    )
    cluster = current["clusters"][0]["cluster"]

    # Jeton à durée limitée, émis pour le ServiceAccount (jamais stocké dans Git).
    token = _kubectl(
        [
            "create",
            "token",
            SERVICE_ACCOUNT,
            "--namespace",
            SERVICE_ACCOUNT_NAMESPACE,
            "--duration",
            args.duration,
        ]
    )

    config = build_kubeconfig(
        server=cluster["server"],
        ca_data=cluster.get("certificate-authority-data", ""),
        token=token,
    )
    args.output.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    try:
        os.chmod(args.output, 0o600)
    except OSError:
        pass

    print(f"Kubeconfig de l'agent écrit dans {args.output} (jeton valable {args.duration}).")
    print(f"Ajoute dans .env : DEPLOYOPS_KUBECONFIG={args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
