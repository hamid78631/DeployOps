from __future__ import annotations

from types import SimpleNamespace

import pytest

from deployops.ui import runner


def test_save_upload_keeps_only_file_name() -> None:
    path = runner.save_upload("../../evil.zip", b"data")
    assert path.name == "evil.zip"
    assert path.read_bytes() == b"data"


def test_resume_payload_approve_and_modify() -> None:
    assert runner.resume_payload("approve").resume == {"decision": "approve"}
    modify = runner.resume_payload("modify", "  python:3.12-slim ")
    assert modify.resume == {
        "decision": "modify",
        "modification_request": "python:3.12-slim",
    }


def test_run_steps_skips_interrupt_key() -> None:
    class FakeAgent:
        def stream(self, payload, config, stream_mode):
            yield {"extract": {}}
            yield {"__interrupt__": ()}

    assert list(runner.run_steps(FakeAgent(), {}, {})) == ["extract"]


def test_get_outcome_review_and_done() -> None:
    interruption = SimpleNamespace(value={"plan": {}})
    review_state = SimpleNamespace(
        tasks=[SimpleNamespace(interrupts=[interruption])], values={}
    )
    done_state = SimpleNamespace(tasks=[], values={"final_report": None})

    class FakeAgent:
        def __init__(self, state):
            self.state = state

        def get_state(self, config):
            return self.state

    assert runner.get_outcome(FakeAgent(review_state), {})["kind"] == "review"
    assert runner.get_outcome(FakeAgent(done_state), {})["kind"] == "done"


def test_start_payload_rejects_non_zip(tmp_path) -> None:
    bad = tmp_path / "x.txt"
    bad.write_text("x")
    with pytest.raises(Exception):
        runner.start_payload(bad, "déploie")


def test_discard_upload_removes_its_temp_folder() -> None:
    path = runner.save_upload("projet.zip", b"data")
    runner.discard_upload(path)
    assert not path.parent.exists()


def test_discard_upload_ignores_folders_it_did_not_create(tmp_path) -> None:
    archive = tmp_path / "projet.zip"
    archive.write_bytes(b"data")
    runner.discard_upload(archive)
    assert archive.exists()
