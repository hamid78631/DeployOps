from zipfile import ZipFile
import hashlib
from pathlib import Path

import pytest
from langgraph.types import Command

import deployops.agent.graph as graph_module
from deployops.agent.schemas import (
    ApplicationDeploymentPlan,
    DeploymentDiagnostic,
    DeploymentPlan,
    DeploymentSubmission,
    GeneratedArtifact,
    GeneratedArtifacts,
)
from deployops.schemas import (
    ApplyAuthorization,
    CommandResult,
    ProjectAnalysis,
    UploadedObjectInfo,
)


class FakeModel:
    """Remplace Groq pour tester le graphe sans appel réseau."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.messages = []

    def with_structured_output(self, schema, **kwargs):
        return self

    def invoke(self, messages):
        self.messages.append(messages)
        return self.responses.pop(0)


def make_artifacts(replicas=1, include_deployment=True):
    """Construit un jeu d'artefacts complet ou volontairement incomplet."""

    files = []

    if include_deployment:
        files.append(
            GeneratedArtifact(
                relative_path="k8s/app.yaml",
                content=f"""apiVersion: apps/v1
kind: Deployment
metadata:
  name: api
  namespace: deployops-target
  labels:
    app: api
spec:
  replicas: {replicas}
  selector:
    matchLabels:
      app: api
  template:
    metadata:
      labels:
        app: api
    spec:
      containers:
        - name: api
          image: deployops/api:latest
          ports:
            - containerPort: 8000
          readinessProbe:
            httpGet:
              path: /
              port: 8000
          livenessProbe:
            httpGet:
              path: /
              port: 8000
          resources:
            requests:
              cpu: 100m
              memory: 256Mi
            limits:
              cpu: 500m
              memory: 512Mi
""",
            )
        )

    files.extend(
        [
            GeneratedArtifact(
                relative_path="k8s/service.yaml",
                content="""apiVersion: v1
kind: Service
metadata:
  name: api
  namespace: deployops-target
spec:
  type: ClusterIP
  selector:
    app: api
  ports:
    - protocol: TCP
      port: 8000
      targetPort: 8000
""",
            ),
            GeneratedArtifact(
                relative_path="Dockerfile.api",
                content="FROM python:3.12-slim\n",
            ),
            GeneratedArtifact(
                relative_path=".github/workflows/deployops.yml",
                content="name: DeployOps CI\n",
            ),
            GeneratedArtifact(relative_path=".dockerignore", content=".venv/\n"),
            GeneratedArtifact(relative_path="README.md", content="# Deployment\n"),
        ]
    )

    return GeneratedArtifacts(files=files)


def test_dockerfile_quality_flags_missing_local_module_and_baked_model(tmp_path):
    from deployops.agent.graph import _dockerfile_quality_issues

    (tmp_path / "app.py").write_text("from features import FEATURES\n")
    (tmp_path / "features.py").write_text("FEATURES = []\n")
    dockerfile = """FROM python:3.11-slim AS builder
COPY requirements-api.txt .
RUN pip install -r requirements-api.txt
FROM python:3.11-slim
COPY app.py .
COPY model.joblib /app/model.joblib
USER app
HEALTHCHECK CMD python -c "pass"
"""

    issues = _dockerfile_quality_issues(
        tmp_path,
        tmp_path / "app.py",
        dockerfile,
        "Dockerfile.app",
        api=True,
    )

    assert any("module local features" in issue for issue in issues)
    assert any("incorporer un modèle absent" in issue for issue in issues)


def test_generated_artifacts_are_split_and_hardened():
    from deployops.agent.graph import _normalize_generated_artifacts

    combined = GeneratedArtifacts(
        files=[
            GeneratedArtifact(
                relative_path="k8s/app.yaml",
                content="""apiVersion: apps/v1
kind: Deployment
metadata:
  name: app
spec:
  template:
    spec:
      containers:
      - name: app
        image: deployops/app:latest
---
apiVersion: v1
kind: Service
metadata:
  name: app
spec: {}
""",
            ),
            GeneratedArtifact(
                relative_path="k8s/training.yaml",
                content="""apiVersion: batch/v1
kind: Job
metadata:
  name: model-training
spec:
  template:
    spec:
      containers:
      - name: trainer
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: model-artifacts
spec: {}
""",
            ),
            GeneratedArtifact(
                relative_path=".dockerignore",
                content="__pycache__/\n*.csv\ndata/\n*.txt\nrequirements*.txt\n",
            ),
        ]
    )

    result = _normalize_generated_artifacts(combined)
    files = {item.relative_path: item.content for item in result.files}

    assert set(files) == {
        "k8s/app-deployment.yaml",
        "k8s/app-service.yaml",
        "k8s/job-training.yaml",
        "k8s/model-pvc.yaml",
        ".dockerignore",
    }
    assert "runAsNonRoot: true" in files["k8s/app-deployment.yaml"]
    assert "runAsUser: 10001" in files["k8s/app-deployment.yaml"]
    assert "runAsGroup: 10001" in files["k8s/app-deployment.yaml"]
    assert "allowPrivilegeEscalation: false" in files["k8s/app-deployment.yaml"]
    assert "readOnlyRootFilesystem: true" in files["k8s/app-deployment.yaml"]
    assert "readinessProbe:" in files["k8s/app-deployment.yaml"]
    assert "livenessProbe:" in files["k8s/app-deployment.yaml"]
    assert "imagePullPolicy: Never" in files["k8s/app-deployment.yaml"]
    assert "runAsNonRoot: true" in files["k8s/job-training.yaml"]
    assert "requests:" in files["k8s/job-training.yaml"]
    assert "limits:" in files["k8s/job-training.yaml"]
    assert "*.csv" not in files[".dockerignore"]
    assert "data/" not in files[".dockerignore"]
    assert "*.txt" not in files[".dockerignore"]
    assert "requirements*.txt" not in files[".dockerignore"]


def test_generated_dockerfiles_copy_imported_local_modules(tmp_path):
    from deployops.agent.graph import _normalize_generated_artifacts

    (tmp_path / "app.py").write_text("from features import FEATURES\n")
    (tmp_path / "train.py").write_text("from features import FEATURES\n")
    (tmp_path / "features.py").write_text("FEATURES = []\n")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "train.csv").write_text("x\n1\n")
    artifacts = GeneratedArtifacts(
        files=[
            GeneratedArtifact(
                relative_path="Dockerfile.app",
                content="FROM python:3.12-slim AS build\nFROM python:3.12-slim\nCOPY app.py /app/app.py\nCOPY model.joblib /app/artifacts/model.joblib\nUSER app\n",
            ),
            GeneratedArtifact(
                relative_path="Dockerfile.train",
                content="FROM python:3.11-slim-bullseye AS build\nFROM python:3.11-slim-bullseye\nCOPY --from=build /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages\nCOPY train.py /app/train.py\nUSER app\n",
            ),
        ]
    )

    result = _normalize_generated_artifacts(artifacts, tmp_path)
    files = {item.relative_path: item.content for item in result.files}

    assert "COPY features.py /app/features.py" in files["Dockerfile.app"]
    assert "model.joblib" not in files["Dockerfile.app"]
    assert "COPY features.py /app/features.py" in files["Dockerfile.train"]
    assert "COPY data /app/data" in files["Dockerfile.train"]
    assert files["Dockerfile.train"].count(
        "FROM python:3.12.8-slim-bookworm"
    ) == 2
    assert "python3.12/site-packages" in files["Dockerfile.train"]


def make_test_graph(
    tmp_path,
    monkeypatch,
    dry_run_code=0,
    rollout_code=0,
    diagnostic_response=None,
    first_artifacts=None,
    revision_artifacts=None,
    revision_artifact_responses=None,
):
    """Prépare un graphe isolé avec outils Kubernetes simulés."""

    workspace = tmp_path / "workspace"
    project = workspace / "project"
    project.mkdir(parents=True)
    archive = tmp_path / "project.zip"

    with ZipFile(archive, "w"):
        pass

    monkeypatch.setattr(graph_module, "WORKSPACE_ROOT", workspace)
    monkeypatch.setattr(
        graph_module,
        "extract_project",
        lambda request: project,
    )
    monkeypatch.setattr(
        graph_module,
        "analyze_project",
        lambda request: ProjectAnalysis(frameworks=["FastAPI"]),
    )
    monkeypatch.setattr(
        graph_module,
        "check_prerequisites",
        lambda: None,
    )

    monkeypatch.setattr(
        graph_module,
        "kubectl_dry_run",
        lambda request: CommandResult(
            command="kubectl",
            returncode=dry_run_code,
            stdout="dry-run OK" if dry_run_code == 0 else "",
            stderr="" if dry_run_code == 0 else "YAML invalide",
        ),
    )

    def fake_get(request):
        outputs = {
            "pods": (
                "NAME READY STATUS RESTARTS AGE\n"
                "api-123 1/1 Running 0 1m\n"
            ),
            "services": (
                "NAME TYPE CLUSTER-IP EXTERNAL-IP PORT(S) AGE\n"
                "api ClusterIP 10.0.0.1 <none> 8000/TCP 1m\n"
            ),
            "deployments": (
                "NAME READY UP-TO-DATE AVAILABLE AGE\n"
                "api 1/1 1 1 1m\n"
            ),
            "events": "LAST SEEN TYPE REASON OBJECT MESSAGE\n",
            "jobs": "NAME STATUS COMPLETIONS DURATION AGE\n",
        }
        return CommandResult(
            command="kubectl",
            returncode=0,
            stdout=outputs[request.resource],
            stderr="",
        )

    monkeypatch.setattr(graph_module, "kubectl_get", fake_get)
    monkeypatch.setattr(
        graph_module,
        "kubectl_rollout_status",
        lambda request: CommandResult(
            command="kubectl",
            returncode=rollout_code,
            stdout=(
                "deployment successfully rolled out"
                if rollout_code == 0
                else ""
            ),
            stderr="" if rollout_code == 0 else "rollout timed out",
        ),
    )
    monkeypatch.setattr(
        graph_module,
        "kubectl_describe",
        lambda request: CommandResult(
            command="kubectl",
            returncode=0,
            stdout=f"Description of {request.resource}/{request.name}",
            stderr="",
        ),
    )
    monkeypatch.setattr(
        graph_module,
        "kubectl_logs",
        lambda request: CommandResult(
            command="kubectl",
            returncode=0,
            stdout="Application logs",
            stderr="",
        ),
    )

    plan = DeploymentPlan(
        applications=[
            ApplicationDeploymentPlan(
                application_name="api",
                port=8000,
            )
        ],
        reason="API FastAPI détectée",
    )

    first_artifacts = first_artifacts or make_artifacts(replicas=1)
    revised_artifacts = revision_artifacts or make_artifacts(replicas=2)

    responses = [plan, first_artifacts]
    if diagnostic_response is not None:
        responses.append(diagnostic_response)
    responses.extend(
        revision_artifact_responses
        if revision_artifact_responses is not None
        else [revised_artifacts]
    )

    fake_model = FakeModel(responses)
    agent = graph_module.build_agent_graph(
        model_factory=lambda: fake_model,
    )
    initial_state = {
        "submission": DeploymentSubmission(
            archive_path=archive,
            user_request="Déploie l'API",
        )
    }
    config = {"configurable": {"thread_id": "test-agent"}}

    return agent, fake_model, initial_state, config


def test_graph_pauses_for_human_review_with_dry_run_result(
    tmp_path,
    monkeypatch,
):
    agent, _, initial_state, config = make_test_graph(
        tmp_path,
        monkeypatch,
    )

    result = agent.invoke(initial_state, config)

    assert result["dry_run_passed"] is True
    assert result["artifacts"].files[0].relative_path == "k8s/app.yaml"
    assert result["__interrupt__"][0].value["decisions"] == [
        "approve",
        "modify",
        "reject",
    ]


def test_three_human_modifications_each_get_a_generation_attempt(
    tmp_path,
    monkeypatch,
):
    revisions = [make_artifacts(replicas=index + 2) for index in range(3)]
    agent, _, initial_state, config = make_test_graph(
        tmp_path,
        monkeypatch,
        revision_artifact_responses=revisions,
    )

    result = agent.invoke(initial_state, config)
    for attempt in range(1, 4):
        result = agent.invoke(
            Command(
                resume={
                    "decision": "modify",
                    "modification_request": f"Révision numéro {attempt}",
                }
            ),
            config,
        )
        assert result["correction_attempts"] == attempt
        assert "__interrupt__" in result
        assert "final_report" not in result


def test_graph_generates_missing_deployment(
    tmp_path,
    monkeypatch,
):
    incomplete_artifacts = make_artifacts(include_deployment=False)
    agent, _, initial_state, config = make_test_graph(
        tmp_path,
        monkeypatch,
        first_artifacts=incomplete_artifacts,
    )

    result = agent.invoke(initial_state, config)

    assert result["dry_run_passed"] is True
    assert result["__interrupt__"][0].value["dry_run_passed"] is True
    assert any(
        "kind: Deployment" in artifact.content
        for artifact in result["artifacts"].files
    )


def test_graph_splits_multiple_kubernetes_resources_in_one_manifest_file(
    tmp_path,
    monkeypatch,
):
    complete = make_artifacts()
    deployment = complete.files[0]
    service = complete.files[1]
    combined = GeneratedArtifacts(
        files=[
            GeneratedArtifact(
                relative_path="k8s/app-deployment.yaml",
                content=deployment.content + "\n---\n" + service.content,
            ),
            *complete.files[2:],
        ]
    )
    agent, _, initial_state, config = make_test_graph(
        tmp_path,
        monkeypatch,
        first_artifacts=combined,
    )

    result = agent.invoke(initial_state, config)

    assert result["dry_run_passed"] is True
    manifest_paths = {
        Path(path).name for path in result["manifest_paths"]
    }
    assert manifest_paths == {"api-deployment.yaml", "api-service.yaml"}


def test_modification_resumes_with_previous_artifacts(
    tmp_path,
    monkeypatch,
):
    agent, fake_model, initial_state, config = make_test_graph(
        tmp_path,
        monkeypatch,
    )
    agent.invoke(initial_state, config)

    result = agent.invoke(
        Command(
            resume={
                "decision": "modify",
                "modification_request": "Passe à trois réplicas",
            }
        ),
        config,
    )

    second_generation_messages = fake_model.messages[2]
    assert "Passe à trois réplicas" in second_generation_messages[1][1]
    assert "kind: Deployment" in second_generation_messages[1][1]
    assert result["artifact_revision"] == 2

def test_partial_revision_preserves_other_generated_files(
    tmp_path,
    monkeypatch,
):
    previous_artifacts = make_artifacts()
    updated_service = previous_artifacts.files[1].content.replace(
        "port: 8000",
        "port: 8001",
    )
    partial_revision = GeneratedArtifacts(
        files=[
            GeneratedArtifact(
                relative_path="k8s/service.yaml",
                content=updated_service,
            )
        ]
    )
    agent, _, initial_state, config = make_test_graph(
        tmp_path,
        monkeypatch,
        first_artifacts=previous_artifacts,
        revision_artifacts=partial_revision,
    )

    agent.invoke(initial_state, config)
    result = agent.invoke(
        Command(
            resume={
                "decision": "modify",
                "modification_request": "Change le port du Service",
            }
        ),
        config,
    )

    paths = {artifact.relative_path for artifact in result["artifacts"].files}
    assert paths == {
        "k8s/app.yaml",
        "k8s/service.yaml",
        "Dockerfile.api",
        ".github/workflows/deployops.yml",
        ".dockerignore",
        "README.md",
    }
    assert result["dry_run_passed"] is True


def test_graph_refuses_human_approval_when_dry_run_fails(
    tmp_path,
    monkeypatch,
):
    agent, _, initial_state, config = make_test_graph(
        tmp_path,
        monkeypatch,
        dry_run_code=1,
    )
    agent.invoke(initial_state, config)

    with pytest.raises(PermissionError, match="dry-run"):
        agent.invoke(
            Command(resume={"decision": "approve"}),
            config,
        )


def test_build_runs_only_after_human_approval(
    tmp_path,
    monkeypatch,
):
    agent, _, initial_state, config = make_test_graph(
        tmp_path,
        monkeypatch,
    )
    build_calls = []
    apply_calls = []

    monkeypatch.setattr(
        graph_module,
        "build_and_load_images",
        lambda **kwargs: build_calls.append(kwargs)
        or ["deployops/api:latest"],
    )
    monkeypatch.setattr(
        graph_module,
        "kubectl_apply",
        lambda request, authorization: apply_calls.append(
            (request, authorization)
        )
        or CommandResult(
            command="kubectl",
            returncode=0,
            stdout="appliqué",
            stderr="",
        ),
    )

    paused = agent.invoke(initial_state, config)
    assert build_calls == []
    assert apply_calls == []
    assert "__interrupt__" in paused

    result = agent.invoke(
        Command(resume={"decision": "approve"}),
        config,
    )

    assert result["image_tags"] == ["deployops/api:latest"]
    assert len(build_calls) == 1
    assert result["final_report"].status == "success"
    assert result["final_report"].pods


def test_apply_uses_digest_from_dry_run_after_human_approval(
    tmp_path,
    monkeypatch,
):
    agent, _, initial_state, config = make_test_graph(
        tmp_path,
        monkeypatch,
    )
    monkeypatch.setattr(
        graph_module,
        "build_and_load_images",
        lambda **kwargs: ["deployops/api:latest"],
    )
    apply_calls = []

    def fake_apply(request, authorization):
        apply_calls.append((request, authorization))
        return CommandResult(
            command="kubectl",
            returncode=0,
            stdout=f"{Path(request.manifest_path).name} appliqué",
            stderr="",
        )

    monkeypatch.setattr(graph_module, "kubectl_apply", fake_apply)

    agent.invoke(initial_state, config)
    result = agent.invoke(
        Command(resume={"decision": "approve"}),
        config,
    )

    assert result["apply_succeeded"] is True
    assert len(apply_calls) == 2

    applied_names = set()

    for request, authorization in apply_calls:
        manifest_path = Path(request.manifest_path)
        expected_digest = hashlib.sha256(
            manifest_path.read_bytes()
        ).hexdigest()

        assert isinstance(authorization, ApplyAuthorization)
        assert authorization.manifest_sha256 == expected_digest
        assert authorization.dry_run_passed is True
        assert authorization.approved_by_human is True

        applied_names.add(manifest_path.name)

    assert applied_names == {"app.yaml", "service.yaml"}
    assert result["final_report"].status == "success"


def test_failed_rollout_generates_diagnostic_and_failure_report(
    tmp_path,
    monkeypatch,
):
    diagnostic = DeploymentDiagnostic(
        category="ReadinessProbeFailed",
        summary="Le Pod API ne devient pas prêt.",
        evidence=["Le rollout Kubernetes a expiré."],
        proposed_fix="Vérifier le chemin de la readiness probe.",
        retryable=False,
    )
    agent, _, initial_state, config = make_test_graph(
        tmp_path,
        monkeypatch,
        rollout_code=1,
        diagnostic_response=diagnostic,
    )
    monkeypatch.setattr(
        graph_module,
        "build_and_load_images",
        lambda **kwargs: ["deployops/api:latest"],
    )
    monkeypatch.setattr(
        graph_module,
        "kubectl_apply",
        lambda request, authorization: CommandResult(
            command="kubectl",
            returncode=0,
            stdout="manifest appliqué",
            stderr="",
        ),
    )

    agent.invoke(initial_state, config)
    result = agent.invoke(
        Command(resume={"decision": "approve"}),
        config,
    )

    assert result["diagnostic"].category == "ReadinessProbeFailed"
    assert result["final_report"].status == "failure"
    assert "ne devient pas prêt" in result["final_report"].summary


def test_retryable_diagnostic_returns_to_human_review(
    tmp_path,
    monkeypatch,
):
    diagnostic = DeploymentDiagnostic(
        category="ReadinessProbeFailed",
        summary="Le Pod API ne devient pas prêt.",
        evidence=["Le rollout Kubernetes a expiré."],
        proposed_fix="Corriger la readiness probe.",
        retryable=True,
    )
    agent, _, initial_state, config = make_test_graph(
        tmp_path,
        monkeypatch,
        rollout_code=1,
        diagnostic_response=diagnostic,
    )
    monkeypatch.setattr(
        graph_module,
        "build_and_load_images",
        lambda **kwargs: ["deployops/api:latest"],
    )
    monkeypatch.setattr(
        graph_module,
        "kubectl_apply",
        lambda request, authorization: CommandResult(
            command="kubectl",
            returncode=0,
            stdout="manifest appliqué",
            stderr="",
        ),
    )

    agent.invoke(initial_state, config)
    result = agent.invoke(
        Command(resume={"decision": "approve"}),
        config,
    )

    assert result["repair_iterations"] == 1
    assert result["correction_attempts"] == 1
    assert "__interrupt__" in result
    assert result["__interrupt__"][0].value["dry_run_passed"] is True


def test_analysis_data_and_models_are_uploaded_to_correct_minio_buckets(
    tmp_path,
    monkeypatch,
):
    agent, fake_model, initial_state, config = make_test_graph(
        tmp_path,
        monkeypatch,
    )
    upload_calls = []

    monkeypatch.setattr(
        graph_module,
        "analyze_project",
        lambda request: ProjectAnalysis(
            frameworks=["FastAPI"],
            data_files=["data/train.csv"],
            model_files=["models/model.joblib"],
        ),
    )

    def fake_upload(request):
        upload_calls.append(request)
        return [
            UploadedObjectInfo(
                source_file=request.files[0],
                bucket=request.bucket,
                object_name=f"{request.bucket}/{request.files[0]}",
                sha256="a" * 64,
                etag="test-etag",
            )
        ]

    monkeypatch.setattr(graph_module, "upload_to_minio", fake_upload)

    result = agent.invoke(initial_state, config)

    assert [call.bucket for call in upload_calls] == ["datasets", "models"]
    assert upload_calls[0].files == ["data/train.csv"]
    assert upload_calls[1].files == ["models/model.joblib"]
    assert len(result["uploaded_assets"]) == 2

    generation_human_message = fake_model.messages[1][1][1]
    assert "models/model.joblib" in generation_human_message
