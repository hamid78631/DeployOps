from __future__ import annotations

import json
import subprocess
from typing import Any

import streamlit as st

from deployops.ui import runner

st.set_page_config(page_title="DeployOps", page_icon="🚀", layout="wide")


def _init_state() -> None:
    defaults = {
        "agent": None,
        "config": None,
        "stage": "submit",  # submit | review | done
        "steps": [],
        "review": None,
        "report": None,
        "error": None,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def _run(payload: Any) -> None:
    """Fait avancer l'agent jusqu'à la prochaine validation ou la fin."""

    agent = st.session_state.agent
    config = st.session_state.config

    try:
        with st.status("L'agent travaille…", expanded=True) as status:
            for node in runner.run_steps(agent, payload, config):
                label = runner.STEP_LABELS.get(node, node)
                st.session_state.steps.append(label)
                st.write(f"✔ {label}")
            status.update(label="Étape terminée", state="complete")

        outcome = runner.get_outcome(agent, config)
    except Exception as exc:  # noqa: BLE001
        st.session_state.error = str(exc)
        st.session_state.stage = "done"
        st.session_state.report = None
        return

    if outcome["kind"] == "review":
        st.session_state.review = outcome["review"]
        st.session_state.stage = "review"
    else:
        st.session_state.report = runner.report_to_dict(outcome["report"])
        st.session_state.error = outcome.get("error")
        st.session_state.stage = "done"


def _reset() -> None:
    for key in ("agent", "config", "review", "report", "error"):
        st.session_state[key] = None
    st.session_state.steps = []
    st.session_state.stage = "submit"


def tab_submit() -> None:
    st.subheader("1. Soumission du projet")

    if st.session_state.stage != "submit":
        st.info("Une session est en cours. Utilise « Nouvelle session » pour recommencer.")
        return

    uploaded = st.file_uploader("Projet ML (fichier .zip)", type=["zip"])
    request = st.text_area(
        "Demande en langage naturel",
        placeholder="Déploie ce projet avec 2 réplicas",
        height=100,
    )

    if st.button("Lancer l'agent", type="primary"):
        if uploaded is None:
            st.error("Ajoute un fichier zip.")
            return
        if len(request.strip()) < 3:
            st.error("La demande doit contenir au moins 3 caractères.")
            return

        archive = None
        try:
            archive = runner.save_upload(uploaded.name, uploaded.getvalue())
            payload = runner.start_payload(archive, request.strip())
            agent, config = runner.new_session()
        except Exception as exc:  # noqa: BLE001
            if archive is not None:
                runner.discard_upload(archive)
            st.error(f"Soumission invalide : {exc}")
            return

        st.session_state.agent = agent
        st.session_state.config = config
        st.session_state.steps = []
        try:
            _run(payload)
        finally:
            # Le zip n'est lu qu'à l'extraction : on le supprime ensuite.
            runner.discard_upload(archive)
        st.rerun()


def tab_plan() -> None:
    st.subheader("2. Plan et validation")

    review = st.session_state.review
    if st.session_state.stage != "review" or not review:
        st.info("Aucun plan en attente de validation.")
        return

    st.markdown("**Plan de déploiement**")
    st.json(review.get("plan", {}))

    if review.get("diagnostic"):
        st.warning("Diagnostic de la tentative précédente")
        st.json(review["diagnostic"])

    st.markdown("**Fichiers générés**")
    for item in review.get("artifacts", {}).get("files", []):
        with st.expander(item["relative_path"]):
            st.code(item["content"], language="yaml")

    passed = bool(review.get("dry_run_passed"))
    if passed:
        st.success("Dry-run réussi")
    else:
        st.error("Dry-run en échec : l'approbation est impossible.")
    if review.get("dry_run_output"):
        st.code(review["dry_run_output"])

    col_a, col_r = st.columns(2)
    if col_a.button("✔ Valider", type="primary", disabled=not passed):
        _run(runner.resume_payload("approve"))
        st.rerun()
    if col_r.button("✖ Refuser"):
        _run(runner.resume_payload("reject"))
        st.rerun()

    modification = st.text_area(
        "Demander des modifications",
        placeholder="Utilise python:3.12-slim",
        key="modification_text",
    )
    if st.button("✎ Envoyer la modification"):
        if len(modification.strip()) < 3:
            st.error("La demande doit contenir au moins 3 caractères.")
        else:
            _run(runner.resume_payload("modify", modification))
            st.rerun()


def _kubectl(args: list[str]) -> str:
    try:
        result = subprocess.run(
            ["kubectl", *args],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except Exception as exc:  # noqa: BLE001
        return f"kubectl indisponible : {exc}"
    return result.stdout if result.returncode == 0 else result.stderr


def tab_follow() -> None:
    st.subheader("3. Suivi")

    if st.session_state.steps:
        for label in st.session_state.steps:
            st.write(f"✔ {label}")
    else:
        st.info("Aucune étape pour le moment.")

    if st.button("Actualiser l'état du cluster"):
        st.markdown("**Pods**")
        st.code(_kubectl(["get", "pods", "-n", "deployops-target"]))
        st.markdown("**Jobs**")
        st.code(_kubectl(["get", "jobs", "-n", "deployops-target"]))


def tab_report() -> None:
    st.subheader("4. Rapport")

    if st.session_state.stage == "review":
        st.info(
            "L'agent attend ta décision dans l'onglet Plan : valider, modifier "
            "ou refuser. Le rapport apparaît quand l'agent a terminé "
            "(succès, échec après les corrections, ou refus)."
        )
        return

    if st.session_state.stage != "done":
        st.info("Le rapport sera disponible à la fin du déploiement.")
        return

    if st.session_state.error and not st.session_state.report:
        st.error(f"Erreur : {st.session_state.error}")
        return

    report = st.session_state.report or {}
    status = report.get("status")
    if status == "success":
        st.success(report.get("summary", "Déployé avec succès"))
    elif status == "blocked":
        st.warning(report.get("summary", "Déploiement bloqué"))
    else:
        st.error(report.get("summary", "Échec du déploiement"))

    st.json(report)


def tab_audit() -> None:
    st.subheader("5. Journal d'audit (MinIO)")

    if not runner.minio_configured():
        st.warning(
            "Variables MINIO_ENDPOINT, MINIO_ROOT_USER et MINIO_ROOT_PASSWORD "
            "absentes du fichier .env."
        )
        return

    limit = st.slider("Nombre d'événements", 10, 200, 50, step=10)
    if st.button("Charger l'audit"):
        try:
            events = runner.read_audit_events(limit)
        except Exception as exc:  # noqa: BLE001
            st.error(f"Lecture impossible : {exc}")
            return
        if not events:
            st.info("Aucun événement.")
            return
        st.dataframe(
            [
                {
                    "timestamp": e.get("timestamp"),
                    "action": e.get("action"),
                    "outcome": e.get("outcome"),
                    "reason": e.get("reason"),
                }
                for e in events
            ],
            width="stretch",
        )
        with st.expander("JSON brut"):
            st.code(json.dumps(events, ensure_ascii=False, indent=2))


def main() -> None:
    _init_state()
    st.title("🚀 DeployOps Agent")

    with st.sidebar:
        st.write(f"Étape : **{st.session_state.stage}**")
        if st.button("Nouvelle session"):
            _reset()
            st.rerun()

    tabs = st.tabs(["Soumission", "Plan", "Suivi", "Rapport", "Audit"])
    with tabs[0]:
        tab_submit()
    with tabs[1]:
        tab_plan()
    with tabs[2]:
        tab_follow()
    with tabs[3]:
        tab_report()
    with tabs[4]:
        tab_audit()


main()
