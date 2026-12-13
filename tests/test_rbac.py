from pathlib import Path

import yaml


def test_agent_role_is_namespaced_and_can_run_training_without_secret_or_delete():
    manifest_path = Path(__file__).parents[1] / "k8s" / "rbac.yaml"
    documents = list(yaml.safe_load_all(manifest_path.read_text(encoding="utf-8")))
    role = next(document for document in documents if document.get("kind") == "Role")

    assert role["metadata"]["namespace"] == "deployops-target"
    rules = role["rules"]
    assert any("jobs" in rule["resources"] and "create" in rule["verbs"] for rule in rules)
    assert any(
        "persistentvolumeclaims" in rule["resources"] and "create" in rule["verbs"]
        for rule in rules
    )
    assert all("delete" not in rule["verbs"] for rule in rules)
    assert all("secrets" not in rule["resources"] for rule in rules)
