from zipfile import ZipFile

from deployops.agent.schemas import FinalDeploymentReport
import deployops as cli


class FakeAgent:
    """Simule les réponses du graphe sans lancer Groq ou Kubernetes."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def invoke(self, payload, config):
        self.calls.append((payload, config))
        return self.responses.pop(0)


def make_interrupt(value):
    """Simule la valeur d'une interruption LangGraph."""

    class FakeInterrupt:
        def __init__(self, interrupt_value):
            self.value = interrupt_value

    return FakeInterrupt(value)


def create_test_archive(tmp_path):
    """Crée un ZIP vide valide pour satisfaire la validation de la soumission."""

    archive = tmp_path / "project.zip"
    with ZipFile(archive, "w"):
        pass
    return str(archive)


def test_cli_prints_success_report(tmp_path, monkeypatch, capsys):
    agent = FakeAgent(
        [
            {
                "final_report": FinalDeploymentReport(
                    status="success",
                    summary="Déploiement terminé.",
                )
            }
        ]
    )
    monkeypatch.setattr(cli, "build_agent_graph", lambda: agent)

    exit_code = cli.main(
        [create_test_archive(tmp_path), "Déploie l'API"]
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "Déploiement terminé." in output
    assert len(agent.calls) == 1


def test_cli_resumes_graph_after_approval(
    tmp_path,
    monkeypatch,
    capsys,
):
    review = {
        "plan": {"reason": "API détectée"},
        "artifacts": {"files": []},
        "dry_run_passed": True,
        "dry_run_output": "dry-run OK",
        "decisions": ["approve", "modify", "reject"],
    }
    agent = FakeAgent(
        [
            {"__interrupt__": [make_interrupt(review)]},
            {
                "final_report": FinalDeploymentReport(
                    status="success",
                    summary="Application approuvée et déployée.",
                )
            },
        ]
    )
    monkeypatch.setattr(cli, "build_agent_graph", lambda: agent)
    monkeypatch.setattr("builtins.input", lambda prompt: "a")

    exit_code = cli.main(
        [create_test_archive(tmp_path), "Déploie l'API"]
    )

    capsys.readouterr()
    assert exit_code == 0
    assert len(agent.calls) == 2
    assert agent.calls[1][0].resume == {"decision": "approve"}


def test_cli_sends_modification_request(
    tmp_path,
    monkeypatch,
    capsys,
):
    review = {
        "plan": {"reason": "API détectée"},
        "artifacts": {"files": []},
        "dry_run_passed": True,
        "dry_run_output": "dry-run OK",
    }
    agent = FakeAgent(
        [
            {"__interrupt__": [make_interrupt(review)]},
            {
                "final_report": FinalDeploymentReport(
                    status="blocked",
                    summary="Limite de corrections atteinte.",
                )
            },
        ]
    )
    monkeypatch.setattr(cli, "build_agent_graph", lambda: agent)
    answers = iter(["m", "Passe à trois réplicas"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))

    exit_code = cli.main(
        [create_test_archive(tmp_path), "Déploie l'API"]
    )

    capsys.readouterr()
    assert exit_code == 2
    assert agent.calls[1][0].resume == {
        "decision": "modify",
        "modification_request": "Passe à trois réplicas",
    }


def test_cli_sends_rejection(tmp_path, monkeypatch, capsys):
    review = {
        "plan": {},
        "artifacts": {},
        "dry_run_passed": True,
        "dry_run_output": "dry-run OK",
    }
    agent = FakeAgent(
        [
            {"__interrupt__": [make_interrupt(review)]},
            {
                "final_report": FinalDeploymentReport(
                    status="blocked",
                    summary="Demande refusée.",
                )
            },
        ]
    )
    monkeypatch.setattr(cli, "build_agent_graph", lambda: agent)
    monkeypatch.setattr("builtins.input", lambda prompt: "r")

    exit_code = cli.main(
        [create_test_archive(tmp_path), "Déploie l'API"]
    )

    capsys.readouterr()
    assert exit_code == 2
    assert agent.calls[1][0].resume == {"decision": "reject"}


def test_cli_returns_failure_code_for_failed_report(
    tmp_path,
    monkeypatch,
    capsys,
):
    agent = FakeAgent(
        [
            {
                "final_report": FinalDeploymentReport(
                    status="failure",
                    summary="Le Pod ne devient pas prêt.",
                )
            }
        ]
    )
    monkeypatch.setattr(cli, "build_agent_graph", lambda: agent)

    exit_code = cli.main(
        [create_test_archive(tmp_path), "Déploie l'API"]
    )

    output = capsys.readouterr().out
    assert exit_code == 1
    assert "Le Pod ne devient pas prêt." in output