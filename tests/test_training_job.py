from pathlib import Path

import pytest

from deployops.schemas import CommandResult
from deployops.agent.training_job import apply_manifests_training_first


def test_training_job_is_applied_and_completed_before_api(
    tmp_path,
):
    job_path = tmp_path / "job.yaml"
    api_path = tmp_path / "api.yaml"

    job_path.write_text(
        "apiVersion: batch/v1\n"
        "kind: Job\n"
        "metadata:\n"
        "  name: model-training\n",
        encoding="utf-8",
    )
    api_path.write_text(
        "apiVersion: apps/v1\n"
        "kind: Deployment\n"
        "metadata:\n"
        "  name: api\n",
        encoding="utf-8",
    )

    events = []

    def fake_apply(request, authorization):
        name = Path(request.manifest_path).name
        events.append(f"apply:{name}")
        return CommandResult(
            command="kubectl",
            returncode=0,
            stdout=f"{name} appliqué",
            stderr="",
        )

    def fake_get(request):
        events.append("wait:job")
        return CommandResult(
            command="kubectl",
            returncode=0,
            stdout="NAME COMPLETIONS DURATION AGE\nmodel-training 1/1 3s 4s",
            stderr="",
        )

    result = apply_manifests_training_first(
        manifest_paths=[str(api_path), str(job_path)],
        manifest_digests={
            str(job_path): "job-digest",
            str(api_path): "api-digest",
        },
        training_required=True,
        approved_by_human=True,
        dry_run_passed=True,
        apply_tool=fake_apply,
        get_tool=fake_get,
        timeout_seconds=1,
        poll_seconds=0,
    )

    assert events == [
        "apply:job.yaml",
        "wait:job",
        "apply:api.yaml",
    ]
    assert result["apply_succeeded"] is True
    assert result["training_job_completed"] is True


def test_training_is_refused_without_training_job(tmp_path):
    api_path = tmp_path / "api.yaml"
    api_path.write_text(
        "apiVersion: apps/v1\n"
        "kind: Deployment\n"
        "metadata:\n"
        "  name: api\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="model-training"):
        apply_manifests_training_first(
            manifest_paths=[str(api_path)],
            manifest_digests={str(api_path): "api-digest"},
            training_required=True,
            approved_by_human=True,
            dry_run_passed=True,
            apply_tool=lambda request, authorization: None,
            get_tool=lambda request: None,
        )


def test_manifest_application_requires_approval_and_dry_run(tmp_path):
    api_path = tmp_path / "api.yaml"
    api_path.write_text(
        "apiVersion: apps/v1\n"
        "kind: Deployment\n"
        "metadata:\n"
        "  name: api\n",
        encoding="utf-8",
    )

    common = {
        "manifest_paths": [str(api_path)],
        "manifest_digests": {str(api_path): "api-digest"},
        "training_required": False,
        "apply_tool": lambda request, authorization: None,
        "get_tool": lambda request: None,
    }

    with pytest.raises(PermissionError, match="approbation"):
        apply_manifests_training_first(
            **common,
            approved_by_human=False,
            dry_run_passed=True,
        )

    with pytest.raises(PermissionError, match="dry-run"):
        apply_manifests_training_first(
            **common,
            approved_by_human=True,
            dry_run_passed=False,
        )