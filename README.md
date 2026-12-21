# DeployOps Agent

Agent IA autonome qui transforme un modèle de Machine Learning en service
déployé sur Kubernetes, à partir d'une demande en langage naturel
(ex. « déploie ce modèle avec 2 réplicas »).

L'agent génère le Dockerfile, les manifestes Kubernetes et le workflow CI,
demande une validation humaine avant d'appliquer, puis corrige ses erreurs.

Projet du module *Cloud Computing et Déploiement des Modèles IA* (3ACI).

## Équipe

| Membre  | Rôle                    | Phases                                   |
|---------|-------------------------|------------------------------------------|
| Hamid   | Infra & sécurité        | Socle K8s, RBAC, MinIO, déploiement, CI  |
| Youssef | Agent & IA              | Outils encadrés, agent LangGraph + Groq  |
| Ikram   | Interface & qualité     | Application churn, IHM Streamlit, benchmark |

## Démarrage

Prérequis : Python 3.12, [uv](https://docs.astral.sh/uv/), Docker, Minikube, kubectl.

    cp .env.example .env    # puis renseigner GROQ_API_KEY et les variables MINIO_*
    uv sync

MinIO doit être joignable depuis le PC (laisser ce terminal ouvert) :

    kubectl port-forward -n deployops-system svc/minio 9000:9000

### Interface web (Streamlit)

    uv run streamlit run src/deployops/ui/app.py

Puis ouvrir http://localhost:8501 : soumission du zip, plan et validation,
suivi, rapport et journal d'audit.

### Ligne de commande

    uv run deployops target-app/churn-project.zip "Déploie ce modèle avec 2 réplicas"

### Agent conteneurisé (Docker Compose, phase 6)

L'agent et son IHM tournent dans une image durcie (non-root, lecture seule),
reliée au réseau Docker de Minikube. Prérequis et explications : [docs/PHASE6.md](docs/PHASE6.md).

    uv run python -m deployops.tools.agent_kubeconfig   # jeton du ServiceAccount (8 h)
    docker compose up --build

Puis ouvrir http://localhost:8090.
