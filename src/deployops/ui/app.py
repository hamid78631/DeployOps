from __future__ import annotations

import json
import os
import subprocess
from typing import Any

import streamlit as st
from dotenv import load_dotenv

from deployops.tools.kubernetes_tools import kubectl_command
from deployops.ui import runner, theme

load_dotenv()  # DEPLOYOPS_KUBECONFIG, MINIO_*, GROQ_* avant tout appel

TARGET_NAMESPACE = "deployops-target"

st.set_page_config(page_title="DeployOps Agent", layout="wide", initial_sidebar_state="collapsed")
st.html(theme.css())


# ---------------------------------------------------------------- état


def _init_state() -> None:
    defaults = {
        "agent": None,
        "config": None,
        "stage": "submit",  # submit | review | done
        "steps": [],
        "nodes": [],
        "review": None,
        "report": None,
        "error": None,
        "revision": 0,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def _run(payload: Any) -> None:
    """Fait avancer l'agent jusqu'à la prochaine validation ou la fin."""

    agent = st.session_state.agent
    config = st.session_state.config

    try:
        with st.status("L'agent travaille", expanded=True) as status:
            for node in runner.run_steps(agent, payload, config):
                label = runner.STEP_LABELS.get(node, node)
                st.session_state.nodes.append(node)
                st.session_state.steps.append(label)
                status.update(label=label)
                st.write(label)
            status.update(label="Étape terminée", state="complete", expanded=False)

        outcome = runner.get_outcome(agent, config)
    except Exception as exc:  # noqa: BLE001
        st.session_state.error = str(exc)
        st.session_state.stage = "done"
        st.session_state.report = None
        return

    if outcome["kind"] == "review":
        st.session_state.review = outcome["review"]
        st.session_state.revision += 1
        st.session_state.stage = "review"
    else:
        st.session_state.report = runner.report_to_dict(outcome["report"])
        st.session_state.error = outcome.get("error")
        st.session_state.stage = "done"


def _reset() -> None:
    for key in ("agent", "config", "review", "report", "error"):
        st.session_state[key] = None
    st.session_state.steps = []
    st.session_state.nodes = []
    st.session_state.revision = 0
    st.session_state.stage = "submit"


def _identity() -> str:
    if os.environ.get("DEPLOYOPS_KUBECONFIG"):
        return "sa/deployops-agent"
    return "kubectl local (admin)"


# ---------------------------------------------------------------- navbar, bandeau, pipeline


def render_header() -> list[str]:
    """Barre du haut et bandeau ; renvoie l'état des 8 étapes pour le rail."""

    report = st.session_state.report or {}
    states = theme.pipeline_states(
        st.session_state.nodes,
        st.session_state.stage,
        report.get("status"),
        bool(st.session_state.error),
    )
    sa = bool(os.environ.get("DEPLOYOPS_KUBECONFIG"))
    minio = runner.minio_configured()
    stage_label = {
        "submit": "en attente d'un projet",
        "review": "validation requise",
        "done": "session terminée",
    }[st.session_state.stage]

    st.html(
        theme.navbar(
            [
                ("shield", "sa/deployops-agent" if sa else "kubectl admin", sa),
                ("database", "minio" if minio else "minio off", minio),
            ],
            stage_label,
        )
        + theme.header(
            f"$ deployops deploy --namespace {TARGET_NAMESPACE}",
            "DeployOps Agent",
            "Du projet de Machine Learning au service Kubernetes : analyse, "
            "génération, dry-run, validation humaine, déploiement.",
            [
                (f"{states.count('done')}/8", "étapes"),
                (st.session_state.revision, "révisions"),
                (len(st.session_state.steps), "actions"),
            ],
        )
    )
    return states


def render_rail(states: list[str]) -> None:
    """Colonne de gauche : pipeline, environnement, action."""

    sa = bool(os.environ.get("DEPLOYOPS_KUBECONFIG"))
    minio = runner.minio_configured()
    st.html(
        theme.rail_card("Pipeline", theme.pipeline(states))
        + theme.rail_card(
            "Environnement",
            theme.key_values(
                [
                    ("server", "Namespace", TARGET_NAMESPACE),
                    ("shield", "Identité", "ServiceAccount" if sa else "admin"),
                    ("database", "Audit", "MinIO" if minio else "non configuré"),
                    ("workflow", "Révision", str(st.session_state.revision)),
                ]
            ),
        )
    )
    if st.button("Nouvelle session", key="new_session", width="stretch"):
        _reset()
        st.rerun()
    st.html(theme.footnote("rien n'est appliqué sans dry-run réussi ni validation humaine"))


# ---------------------------------------------------------------- 1. soumission


def tab_submit() -> None:
    st.html(
        theme.section(
            "01",
            "Soumettre un projet",
            "Une archive zip contenant un projet Python (FastAPI ou Flask, "
            "requirements, script d'entraînement facultatif) et ta demande en "
            "langage naturel.",
            "upload",
        )
    )

    if st.session_state.stage != "submit":
        st.html(
            theme.banner(
                "Une session est en cours",
                "Termine-la dans les onglets suivants, ou démarre une nouvelle "
                "session avec le bouton « Nouvelle session ».",
            )
        )
        return

    left, right = st.columns([3, 2], gap="large")
    with left:
        uploaded = st.file_uploader("Archive du projet", type=["zip"])
        request = st.text_area(
            "Demande",
            placeholder="Déploie ce modèle de churn avec 2 réplicas",
            height=120,
        )
        start = st.button("Lancer l'agent", type="primary", key="launch")

    with right:
        with st.container(border=True):
            st.markdown("**Ce qui va se passer**")
            st.markdown(
                "1. Extraction et analyse statique du projet\n"
                "2. Envoi des données et modèles vers MinIO\n"
                "3. Plan et fichiers générés par le LLM\n"
                "4. Dry-run côté serveur Kubernetes\n"
                "5. **Pause** : ta validation est requise"
            )
            st.caption("Le code du projet n'est jamais exécuté sur ce poste.")

    if not start:
        return
    if uploaded is None:
        st.error("Ajoute une archive zip.")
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
    st.session_state.nodes = []
    try:
        _run(payload)
    finally:
        # Le zip n'est lu qu'à l'extraction : on le supprime ensuite.
        runner.discard_upload(archive)
    st.rerun()


# ---------------------------------------------------------------- 2. plan


def _render_plan(plan: dict[str, Any]) -> None:
    training = plan.get("training_required")
    st.html(
        theme.tag("Entraînement requis", "info")
        if training
        else theme.tag("Pas d'entraînement", "idle")
    )
    if plan.get("reason"):
        st.caption(plan["reason"])

    for app in plan.get("applications", []):
        st.markdown(f"**{app.get('application_name', 'application')}**")
        st.html(
            theme.facts(
                [
                    ("Réplicas", app.get("replicas", "—")),
                    ("Port", app.get("port", "—")),
                    ("Exposition", app.get("exposure", "—")),
                    ("CPU", app.get("cpu_request", "—")),
                    ("Mémoire", app.get("memory_request", "—")),
                ]
            )
        )


def _render_files(files: list[dict[str, Any]]) -> None:
    if not files:
        st.html(theme.empty("Aucun fichier généré."))
        return

    groups: dict[str, list[dict[str, Any]]] = {}
    for item in files:
        groups.setdefault(theme.file_group(item["relative_path"]), []).append(item)
    order = [g for g in ("Images", "Kubernetes", "CI", "Autres") if g in groups]

    nav, view = st.columns([1, 3], gap="medium")
    with nav:
        group = st.radio(
            "Catégorie",
            order,
            format_func=lambda g: f"{g} ({len(groups[g])})",
            key=f"file_group_{st.session_state.revision}",
        )
        paths = [f["relative_path"] for f in groups[group]]
        chosen = st.radio(
            "Fichier",
            paths,
            key=f"file_{group}_{st.session_state.revision}",
        )
    with view:
        item = next(f for f in groups[group] if f["relative_path"] == chosen)
        st.caption(item["relative_path"])
        st.code(item["content"], language=theme.code_language(chosen), line_numbers=True)


def tab_plan() -> None:
    st.html(
        theme.section(
            "02",
            "Plan et validation",
            "Relis le plan et les fichiers générés. L'approbation n'est possible "
            "que si le dry-run côté serveur a réussi.",
            "clipboard",
        )
    )

    review = st.session_state.review
    if st.session_state.stage != "review" or not review:
        st.html(theme.empty("Aucun plan en attente de validation.", "clipboard"))
        return

    passed = bool(review.get("dry_run_passed"))
    if passed:
        st.html(theme.banner("Dry-run réussi", "Kubernetes accepte tous les manifestes générés.", "ok"))
    else:
        st.html(
            theme.banner(
                "Dry-run en échec",
                "L'approbation est désactivée. Demande une modification ou refuse.",
                "bad",
            )
        )

    diagnostic = review.get("diagnostic")
    if diagnostic:
        with st.container(border=True):
            st.html(theme.tag(f"Diagnostic : {diagnostic.get('category', 'Unknown')}", "warn"))
            st.write(diagnostic.get("summary", ""))
            if diagnostic.get("proposed_fix"):
                st.caption(f"Correction proposée : {diagnostic['proposed_fix']}")

    st.html(theme.subheading("Plan de déploiement", "workflow"))
    _render_plan(review.get("plan", {}))

    assets = review.get("uploaded_assets") or []
    if assets:
        st.html(theme.subheading("Données envoyées vers MinIO", "database"))
        st.html(theme.plain_list(f"{a.get('bucket')}/{a.get('object_name')}" for a in assets))

    st.html(theme.subheading("Fichiers générés", "package"))
    _render_files(review.get("artifacts", {}).get("files", []))

    if review.get("dry_run_output"):
        with st.expander("Sortie du dry-run"):
            st.code(review["dry_run_output"], language="text")

    st.html(theme.subheading("Décision", "check"))
    with st.container(border=True):
        col_a, col_r, _ = st.columns([1.6, 1, 2.4])
        if col_a.button("Valider et déployer", type="primary", disabled=not passed):
            _run(runner.resume_payload("approve"))
            st.rerun()
        if col_r.button("Refuser", key="reject"):
            _run(runner.resume_payload("reject"))
            st.rerun()

        modification = st.text_area(
            "Ou demander une modification",
            placeholder="Utilise 3 réplicas et l'image python:3.12-slim",
            key="modification_text",
        )
        if st.button("Envoyer la modification", key="send_modification"):
            if len(modification.strip()) < 3:
                st.error("La demande doit contenir au moins 3 caractères.")
            else:
                _run(runner.resume_payload("modify", modification))
                st.rerun()


# ---------------------------------------------------------------- 3. suivi


def _kubectl(args: list[str]) -> tuple[bool, str]:
    try:
        result = subprocess.run(
            kubectl_command(args),  # même identité que l'agent
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"kubectl indisponible : {exc}"
    if result.returncode != 0:
        return False, result.stderr.strip()
    return True, result.stdout


def _pod_rows(raw: str) -> list[dict[str, Any]]:
    rows = []
    for pod in json.loads(raw).get("items", []):
        statuses = pod.get("status", {}).get("containerStatuses", []) or []
        ready = sum(1 for s in statuses if s.get("ready"))
        waiting = next(
            (s["state"]["waiting"].get("reason") for s in statuses if "waiting" in s.get("state", {})),
            None,
        )
        rows.append(
            {
                "Pod": pod["metadata"]["name"],
                "État": waiting or pod.get("status", {}).get("phase", "?"),
                "Prêts": f"{ready}/{len(statuses)}",
                "Redémarrages": sum(s.get("restartCount", 0) for s in statuses),
            }
        )
    return rows


def _job_rows(raw: str) -> list[dict[str, Any]]:
    rows = []
    for job in json.loads(raw).get("items", []):
        status = job.get("status", {})
        state = "Terminé" if status.get("succeeded") else "Échec" if status.get("failed") else "En cours"
        rows.append({"Job": job["metadata"]["name"], "État": state})
    return rows


def tab_follow() -> None:
    st.html(
        theme.section(
            "03",
            "Suivi",
            f"Étapes franchies par l'agent et état du namespace {TARGET_NAMESPACE}.",
            "activity",
        )
    )

    left, right = st.columns([2, 3], gap="large")
    with left:
        st.html(theme.subheading("Journal de la session", "activity"))
        if st.session_state.steps:
            st.html(theme.plain_list(f"{i:02d}  {label}" for i, label in enumerate(st.session_state.steps, 1)))
        else:
            st.html(theme.empty("Aucune étape pour le moment.", "terminal"))

    with right:
        head, action = st.columns([3, 1])
        head.html(theme.subheading("Cluster", "server"))
        refresh = action.button("Actualiser", key="refresh", width="stretch")
        if not refresh:
            st.html(theme.empty("Clique sur Actualiser pour interroger le cluster.", "server"))
            return

        ok, raw = _kubectl(["get", "pods", "-n", TARGET_NAMESPACE, "-o", "json"])
        if not ok:
            st.html(theme.banner("Lecture des pods impossible", raw, "bad"))
        else:
            pods = _pod_rows(raw)
            if pods:
                st.dataframe(pods, hide_index=True, width="stretch")
            else:
                st.html(theme.empty("Aucun pod."))

        ok, raw = _kubectl(["get", "jobs", "-n", TARGET_NAMESPACE, "-o", "json"])
        if ok:
            jobs = _job_rows(raw)
            if jobs:
                st.dataframe(jobs, hide_index=True, width="stretch")
        st.html(theme.footnote(f"Interrogé avec l'identité : {_identity()}"))


# ---------------------------------------------------------------- 4. rapport


def tab_report() -> None:
    st.html(theme.section("04", "Rapport", "Bilan final de la session.", "file"))

    if st.session_state.stage == "review":
        st.html(
            theme.banner(
                "Décision attendue",
                "L'agent attend ta validation dans l'onglet Plan. Le rapport "
                "apparaîtra à la fin : succès, échec après corrections, ou refus.",
            )
        )
        return

    if st.session_state.stage != "done":
        st.html(theme.empty("Le rapport sera disponible à la fin du déploiement.", "file"))
        return

    if st.session_state.error and not st.session_state.report:
        st.html(theme.banner("Erreur de l'agent", st.session_state.error, "bad"))
        return

    report = st.session_state.report or {}
    status = report.get("status")
    kind, title = {
        "success": ("ok", "Déploiement réussi"),
        "blocked": ("warn", "Déploiement bloqué"),
    }.get(status, ("bad", "Échec du déploiement"))
    st.html(theme.banner(title, report.get("summary", ""), kind))

    st.html(
        theme.facts(
            [
                ("Statut", {"success": "succès", "failure": "échec", "blocked": "bloqué"}.get(status, "—")),
                ("Corrections", report.get("correction_attempts", 0)),
                ("Pods", len(report.get("pods", []))),
                ("Services", len(report.get("services", []))),
            ]
        )
    )

    left, right = st.columns(2, gap="large")
    with left:
        if report.get("pods"):
            st.html(theme.subheading("Pods", "package"))
            st.html(theme.plain_list(report["pods"]))
    with right:
        if report.get("services"):
            st.html(theme.subheading("Services", "server"))
            st.html(theme.plain_list(report["services"]))

    extra = [
        (label, report[key])
        for key, label in (("model_location", "Modèle"), ("audit_prefix", "Préfixe d'audit"))
        if report.get(key)
    ]
    if extra:
        st.html(theme.facts(extra, mono=True))

    with st.expander("Rapport complet (JSON)"):
        st.json(report)


# ---------------------------------------------------------------- 5. audit

OUTCOME_LABELS = {
    "success": "succès",
    "failure": "échec",
    "blocked": "bloqué",
    "started": "démarré",
}


def tab_audit() -> None:
    st.html(
        theme.section(
            "05",
            "Journal d'audit",
            "Chaque action de l'agent est écrite dans le bucket MinIO audit : "
            "qui, quoi, quand, pourquoi, et avec quel résultat.",
            "shield",
        )
    )

    if not runner.minio_configured():
        st.html(
            theme.banner(
                "MinIO non configuré",
                "Renseigne MINIO_ENDPOINT, MINIO_ROOT_USER et MINIO_ROOT_PASSWORD "
                "dans .env, puis ouvre le port-forward vers le Service minio.",
                "warn",
            )
        )
        return

    c1, c2, c3 = st.columns([2, 2, 1], gap="medium")
    limit = c1.select_slider("Événements", options=[25, 50, 100, 200], value=50)
    outcomes = c2.multiselect(
        "Résultat",
        list(OUTCOME_LABELS),
        format_func=OUTCOME_LABELS.get,
        placeholder="Tous",
    )
    c3.write("")
    load = c3.button("Charger", type="primary", key="load_audit", width="stretch")

    if load:
        try:
            st.session_state.audit_events = runner.read_audit_events(limit)
        except Exception as exc:  # noqa: BLE001
            st.html(theme.banner("Lecture impossible", str(exc), "bad"))
            return

    events = st.session_state.get("audit_events")
    if events is None:
        st.html(theme.empty("Clique sur Charger pour lire les derniers événements.", "shield"))
        return
    if outcomes:
        events = [e for e in events if e.get("outcome") in outcomes]
    if not events:
        st.html(theme.empty("Aucun événement."))
        return

    counts = {o: sum(1 for e in events if e.get("outcome") == o) for o in OUTCOME_LABELS}
    st.html(theme.facts([("Total", len(events))] + [(OUTCOME_LABELS[o], n) for o, n in counts.items()]))

    st.dataframe(
        [
            {
                "Horodatage": (e.get("timestamp") or "")[:19].replace("T", " "),
                "Action": e.get("action"),
                "Résultat": OUTCOME_LABELS.get(e.get("outcome"), e.get("outcome")),
                "Raison": e.get("reason"),
            }
            for e in events
        ],
        hide_index=True,
        width="stretch",
    )
    with st.expander("JSON brut"):
        st.code(json.dumps(events, ensure_ascii=False, indent=2), language="json")


# ---------------------------------------------------------------- page


def main() -> None:
    _init_state()
    states = render_header()

    rail, content = st.columns([1.25, 3], gap="medium")
    with rail:
        render_rail(states)
    with content:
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
