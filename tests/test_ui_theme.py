from __future__ import annotations

from deployops.ui import theme


def test_generated_text_is_escaped_before_reaching_the_page() -> None:
    """Un nom de fichier ou un résumé du LLM ne peut pas injecter de HTML."""

    hostile = '<img src=x onerror="alert(1)">'

    for rendered in (
        theme.banner(hostile, hostile),
        theme.facts([(hostile, hostile)]),
        theme.plain_list([hostile]),
        theme.tag(hostile),
        theme.section("01", hostile, hostile),
    ):
        assert '<img src=x onerror="alert(1)">' not in rendered
        assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in rendered


def test_unknown_css_kind_falls_back_to_a_safe_class() -> None:
    assert 'class="hp-badge hp-badge--neutral"' in theme.tag("x", 'ok" onclick="x')
    assert 'class="hp-banner info"' in theme.banner("x", kind="nope")


def test_icons_are_inline_images_without_external_requests() -> None:
    """Les icônes sont des data URI : aucune requête externe, aucun <svg> brut."""

    rendered = theme.icon("rocket", 16, "#FFFFFF")
    assert rendered.startswith('<img class="ui-icon" src="data:image/svg+xml;base64,')
    assert "<svg" not in rendered
    # Une couleur non conforme retombe sur la couleur par défaut.
    assert theme.icon("rocket", color='red" onload="x') == theme.icon("rocket")


def test_pipeline_waits_on_human_review() -> None:
    nodes = ["extract", "analyze", "store_assets", "plan", "generate", "dry_run"]
    states = theme.pipeline_states(nodes, "review", None, False)

    assert states[:5] == ["done"] * 5
    assert states[5] == "current"
    assert states[6:] == ["todo", "todo"]


def test_pipeline_marks_a_successful_run_as_done() -> None:
    nodes = [n for _, members in theme.PIPELINE for n in members if n not in {"failure_report", "blocked"}]
    states = theme.pipeline_states(nodes, "done", "success", False)

    assert states == ["done"] * 8


def test_pipeline_shows_where_an_error_stopped_the_agent() -> None:
    states = theme.pipeline_states(["extract", "analyze"], "done", None, True)

    assert states[:2] == ["done", "done"]
    assert states[2] == "failed"


def test_generated_files_are_grouped_and_highlighted() -> None:
    assert theme.file_group("Dockerfile.train") == "Images"
    assert theme.file_group(".dockerignore") == "Images"
    assert theme.file_group("k8s/app-deployment.yaml") == "Kubernetes"
    assert theme.file_group(".github/workflows/ci.yml") == "CI"
    assert theme.file_group("README.md") == "Autres"
    assert theme.code_language("Dockerfile.app") == "docker"
    assert theme.code_language("k8s/job.yaml") == "yaml"


def test_brand_logo_is_embedded_from_local_assets() -> None:
    """Le logo Phosphor est lu depuis le dépôt et intégré en data URI."""

    rendered = theme.brand_mark()
    assert rendered.startswith('<img class="ui-icon" src="data:image/svg+xml;base64,')
