# syntax=docker/dockerfile:1
#
# Image de DeployOps Agent : l'agent LangGraph et son IHM Streamlit
# (l'IHM exécute l'agent dans le même processus, d'où une seule image).
#
# Les 7 règles Docker du cours (S02) :
#   1. image de base slim, version épinglée (pas de « latest ») ;
#   2. multi-stage : uv, le téléchargement de kubectl et le build restent hors de l'image finale ;
#   3. dépendances copiées et installées AVANT le code (cache des couches) ;
#   4. .dockerignore : ni secrets (.env, kubeconfig*), ni .git, ni tests ;
#   5. utilisateur non-root (UID 10001) ;
#   6. pas de cache pip/uv dans l'image (cache BuildKit monté le temps du build) ;
#   7. HEALTHCHECK et port documenté (EXPOSE).
#
# Construction (depuis la racine du dépôt) : docker compose build

ARG PYTHON_IMAGE=python:3.12.16-slim-bookworm

# ── Étape 1 : environnement Python figé par uv.lock ─────────────────────
FROM ${PYTHON_IMAGE} AS builder

COPY --from=ghcr.io/astral-sh/uv:0.12.23 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /build

# Dépendances seules d'abord : cette couche ne change que si uv.lock change.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# Puis le code, installé comme un paquet (pas en mode éditable).
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable


# ── Étape 2 : kubectl, téléchargé et vérifié par empreinte SHA-256 ───────
FROM ${PYTHON_IMAGE} AS kubectl

# Version alignée sur le cluster Minikube (v1.37) : écart de version supporté ±1.
ARG KUBECTL_VERSION=v1.37.4
ARG TARGETARCH=amd64

RUN python - <<'PY'
import hashlib, os, urllib.request

base = f"https://dl.k8s.io/release/{os.environ['KUBECTL_VERSION']}/bin/linux/{os.environ['TARGETARCH']}/kubectl"
binary = urllib.request.urlopen(base, timeout=120).read()
expected = urllib.request.urlopen(base + ".sha256", timeout=60).read().decode().split()[0]
if hashlib.sha256(binary).hexdigest() != expected:
    raise SystemExit("Empreinte SHA-256 de kubectl invalide")
with open("/kubectl", "wb") as f:
    f.write(binary)
os.chmod("/kubectl", 0o755)
PY


# ── Étape 3 : image finale ──────────────────────────────────────────────
FROM ${PYTHON_IMAGE} AS runtime

LABEL org.opencontainers.image.title="deployops-agent-ui" \
      org.opencontainers.image.description="DeployOps Agent : agent LangGraph + IHM Streamlit" \
      org.opencontainers.image.source="https://github.com/hamid78631/DeployOps"

# HOME et DOCKER_CONFIG dans /tmp : le système de fichiers du conteneur est en
# lecture seule (docker-compose.yml), seul /tmp (tmpfs) est inscriptible.
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp/home \
    DOCKER_CONFIG=/tmp/home/.docker \
    DEPLOYOPS_RUNTIME=container

RUN groupadd --gid 10001 deployops \
 && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin deployops

# Clients seulement : le CLI docker (et buildx) parle au Docker de la machine
# par le socket monté, kubectl à l'API du cluster. Aucun démon ne tourne dans ce conteneur.
COPY --from=docker:29.10.2-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:29.10.2-cli /usr/local/libexec/docker/cli-plugins/docker-buildx \
     /usr/local/libexec/docker/cli-plugins/docker-buildx
COPY --from=kubectl /kubectl /usr/local/bin/kubectl
COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY .streamlit ./.streamlit

USER 10001:10001

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"]

CMD ["streamlit", "run", "/opt/venv/lib/python3.12/site-packages/deployops/ui/app.py", \
     "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
