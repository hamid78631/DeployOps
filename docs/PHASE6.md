# Phase 6 — Agent conteneurisé et déployé

**Responsable :** Hamid · Exigence du cahier des charges : « agent conteneurisé et déployé ».

## 1. Décision : Docker Compose sur la machine

L'agent et son IHM forment **une seule image** : l'IHM Streamlit exécute le graphe
LangGraph dans son propre processus (`src/deployops/ui/runner.py`). Deux images
séparées n'apporteraient rien.

Cette image est lancée avec **Docker Compose sur la machine**, et non dans un Pod de
`deployops-system`. Trois raisons (section 8, question 2 de `PHASES.md`) :

1. L'agent doit vérifier le cluster avant de travailler. Un Pod ne peut pas démarrer le
   cluster qui le contient.
2. L'agent construit des images. Dans un Pod, il faudrait un démon Docker ou Kaniko
   dans le cluster.
3. La démonstration se fait sur un poste avec Minikube : Compose est la mise en service
   la plus simple à expliquer et à relancer.

## 2. Architecture

```
 Machine (Docker Desktop)
 ┌───────────────────────────────────────────────────────────────────┐
 │  réseau Docker « minikube »                                       │
 │  ┌──────────────────────────────┐     ┌────────────────────────┐  │
 │  │ deployops-agent-ui           │     │ minikube (192.168.49.2)│  │
 │  │  Streamlit + agent LangGraph │────►│  API  :8443  (jeton SA)│  │
 │  │  kubectl, docker CLI         │────►│  dockerd :2376 (TLS)   │  │
 │  │  UID 10001, lecture seule    │     │  deployops-target …    │  │
 │  └──────────────┬───────────────┘     └────────────────────────┘  │
 │                 │ host.docker.internal:9000                       │
 │                 ▼                                                 │
 │   kubectl port-forward svc/minio 9000:9000  (sur la machine)      │
 └───────────────────────────────────────────────────────────────────┘
        ▲  http://localhost:8090 (lié à 127.0.0.1 seulement)
```

**Mode conteneur de l'agent.** L'image définit `DEPLOYOPS_RUNTIME=container`, qui change
trois outils :

| Outil | Sur la machine (`uv run`) | Dans le conteneur |
|---|---|---|
| `check_prerequisites` | `docker version`, `minikube status`, `minikube start` si besoin | `docker version` (démon de Minikube) puis `kubectl get --raw /readyz` ; **jamais** `minikube start` |
| `docker_build` | démon de Docker Desktop | démon de **Minikube** (`DOCKER_HOST=tcp://192.168.49.2:2376`) |
| `load_image` | `minikube image load` | `docker image inspect` : l'image est déjà dans Minikube |

`DEPLOYOPS_KUBE_SERVER` remplace l'adresse de l'API écrite dans `kubeconfig-agent`
(`127.0.0.1:<port>`, qui désignerait le conteneur lui-même) par `https://192.168.49.2:8443`.
Le certificat de l'API couvre cette adresse, et seule une URL `https://` est acceptée.

## 3. Le Dockerfile et les 7 règles du cours (S02)

| Règle | Application |
|---|---|
| Image slim épinglée | `python:3.12.12-slim-bookworm`, `uv:0.12.23`, `docker:28.5.1-cli`, kubectl `v1.37.0` |
| Multi-stage | `builder` (uv) → `kubectl` (téléchargement) → `runtime` ; uv et les caches restent dehors |
| Dépendances avant le code | `pyproject.toml` + `uv.lock` installés avant `src/` |
| `.dockerignore` | exclut `.env`, `kubeconfig*`, `*.pem`, `.git`, tests, docs |
| Non-root | utilisateur `deployops`, UID/GID 10001 |
| Pas de cache dans l'image | cache uv monté par BuildKit le temps du build |
| Santé et port | `HEALTHCHECK` sur `/_stcore/health`, `EXPOSE 8501` |

kubectl est téléchargé depuis `dl.k8s.io` et **son empreinte SHA-256 est vérifiée** avant
d'être copié dans l'image.

## 4. Sécurité du conteneur

- **Aucun secret dans l'image** : la clé Groq et les identifiants MinIO arrivent par
  `env_file: .env` au lancement ; le kubeconfig et les certificats sont montés en lecture seule.
- **Identité Kubernetes limitée** : le conteneur utilise le jeton du ServiceAccount
  `deployops-agent` (8 h). Le RBAC de `k8s/rbac.yaml` s'applique, sans droit `delete`.
- **Durcissement Compose** : `read_only: true` (seul `/tmp` est inscriptible, en tmpfs de 1 Go),
  `cap_drop: ALL`, `no-new-privileges`, `mem_limit: 2g`, `cpus: 2`, `pids_limit: 256`.
- **IHM non exposée au réseau local** : port publié sur `127.0.0.1` uniquement.
- **Pas de socket Docker de la machine** : le conteneur ne monte pas `/var/run/docker.sock`.
  Il ne parle qu'au démon de Minikube, jamais à celui de Docker Desktop.
- **Certificats montés un par un** : `ca.pem`, `cert.pem` et `key.pem`, mais pas `ca-key.pem`
  (clé privée de l'autorité de Minikube).

**Limite assumée.** Le certificat client du démon Docker de Minikube donne un accès complet
à ce démon, donc au nœud. C'est un droit plus large que le RBAC de l'agent. Il est
nécessaire pour construire les images. En production, on le remplacerait par un service de
build isolé (Kaniko, BuildKit sans root) et un registre d'images.

## 5. Lancer (commandes à taper soi-même)

1. Docker Desktop lancé, puis le cluster :

   ```powershell
   minikube start
   ```

2. Le kubeconfig de l'agent (à refaire toutes les 8 h) :

   ```powershell
   uv run python -m deployops.tools.agent_kubeconfig
   ```

3. MinIO joignable (terminal laissé ouvert) :

   ```powershell
   kubectl port-forward -n deployops-system svc/minio 9000:9000
   ```

4. Dans `.env`, ajouter les variables de la phase 6 (voir `.env.example`), notamment :

   ```
   MINIKUBE_CERTS=C:/Users/<toi>/.minikube/certs
   ```

   Vérifier aussi que `minikube ip` affiche bien `192.168.49.2` (sinon, renseigner `MINIKUBE_IP`).

5. Construire et lancer :

   ```powershell
   docker compose up --build
   ```

6. Ouvrir http://localhost:8090 : le haut de page doit afficher `sa/deployops-agent`.

Arrêt : `docker compose down`.

## 6. Vérifications

```powershell
docker compose ps
docker inspect --format "{{.State.Health.Status}}" deployops-agent-ui
docker exec deployops-agent-ui id
docker exec deployops-agent-ui kubectl --kubeconfig /run/deployops/kubeconfig-agent --server https://192.168.49.2:8443 auth can-i delete pods -n deployops-target
docker exec deployops-agent-ui docker info --format "{{.Name}}"
```

Résultats attendus :

1. `docker compose ps` : le conteneur est `running`.
2. L'état de santé est `healthy`.
3. `id` renvoie `uid=10001`, pas root.
4. `auth can-i delete pods` répond `no` : le RBAC s'applique bien depuis le conteneur.
5. `docker info` renvoie `minikube` : le conteneur parle au démon de Minikube.

Scan de l'image :

```powershell
trivy image --severity HIGH,CRITICAL --ignore-unfixed deployops/agent-ui:0.1.0
```

## 7. Problèmes fréquents

| Symptôme | Cause et solution |
|---|---|
| `network minikube declared as external, but could not be found` | Le cluster n'a pas été démarré avec le pilote docker : `minikube start`. |
| `Renseigne MINIKUBE_CERTS dans .env` | Variable absente de `.env` (étape 4). |
| `kubeconfig-agent` devient un **dossier** | Le fichier n'existait pas au premier `up` : le supprimer, relancer l'étape 2, puis `docker compose up`. |
| `Unauthorized` dans l'IHM | Jeton expiré (8 h) : relancer l'étape 2, puis `docker compose restart`. |
| MinIO injoignable | Le port-forward (étape 3) est arrêté. |
| `x509: certificate is valid for …` | L'adresse du nœud a changé : `minikube ip`, puis `MINIKUBE_IP` dans `.env`. |
