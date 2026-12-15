from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).parents[1] / "src" / "deployops" / "ui" / "app.py"


def test_streamlit_app_loads_with_its_five_tabs() -> None:
    """L'IHM se charge sans erreur : dépendances présentes et imports valides."""

    app = AppTest.from_file(str(APP_PATH), default_timeout=60).run()

    assert not app.exception
    assert [tab.label for tab in app.tabs] == [
        "Soumission",
        "Plan",
        "Suivi",
        "Rapport",
        "Audit",
    ]
