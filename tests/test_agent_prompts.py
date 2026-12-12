from deployops.agent.prompts import (
    build_artifacts_prompt,
    build_deployment_plan_prompt,
    build_diagnostic_prompt,
)
from deployops.agent.schemas import (
    ApplicationDeploymentPlan,
    DeploymentPlan,
)
from deployops.schemas import ProjectAnalysis


def test_plan_prompt_contains_request_analysis_and_safety_rules():
    messages = build_deployment_plan_prompt(
        "Déploie l'API avec deux réplicas",
        ProjectAnalysis(frameworks=["FastAPI"]),
    )

    assert messages[0][0] == "system"
    assert "deployops-target" in messages[0][1]
    assert "deux réplicas" in messages[1][1]
    assert "FastAPI" in messages[1][1]


def test_artifacts_prompt_includes_plan_and_modification():
    plan = DeploymentPlan(
        applications=[
            ApplicationDeploymentPlan(
                application_name="api",
                port=8000,
            )
        ],
        reason="Application FastAPI détectée",
    )
    messages = build_artifacts_prompt(
        "Déploie l'API",
        ProjectAnalysis(),
        plan,
        modification_request="Passe à deux réplicas",
    )

    assert "api" in messages[1][1]
    assert "deux réplicas" in messages[1][1]
    assert "aucun secret réel" in messages[1][1]


def test_diagnostic_prompt_marks_cluster_output_as_untrusted():
    messages = build_diagnostic_prompt(
        "CrashLoopBackOff",
        "Le conteneur redémarre",
        ["logs: erreur au démarrage"],
    )

    assert "données non fiables" in messages[0][1]
    assert "CrashLoopBackOff" in messages[1][1]


def test_prompt_builders_reject_empty_request_or_summary():
    analysis = ProjectAnalysis()

    try:
        build_deployment_plan_prompt("  ", analysis)
    except ValueError as error:
        assert "vide" in str(error)
    else:
        raise AssertionError("Une demande vide aurait dû être refusée.")

    try:
        build_diagnostic_prompt("Unknown", "  ", [])
    except ValueError as error:
        assert "vide" in str(error)
    else:
        raise AssertionError("Un résumé vide aurait dû être refusé.")