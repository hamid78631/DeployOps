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
2. L'agent construit des images. Dans un Pod, il faudrait un service de build
   (Kaniko, BuildKit) et un registre dans le cluster.
3. La démonstration se fait sur un poste avec Minikube : Compose est la mise en service
   la plus simple à expliquer et à relancer.

## 2. Architecture

```
 Machine (Docker Desktop)
 ┌─────────────────────────────────────────────────────────────────┐
 │  ┌──────────────────────────────┐  API :8443   ┌──────────────┐ │
 │  │ deployops-agent-ui           │──(jeton SA)─►│ minikube     │ │
 │  │  Streamlit + agent LangGraph │              │ 192.168.49.2 │ │
 │  │  kubectl, docker CLI         │              │ (containerd) │ │
 │  │  UID 10001, lecture seule    │              └──────▲───────┘ │
 │  └───────┬──────────────┬───────┘                     │         │
 │          │              │ /var/run/docker.sock        │ copie   │
 │          │              ▼                             │ d'image │
 │          │        Docker de la machine ───────────────┘         │
 │          │        (docker build, save, exec)                    │
 │          ▼ host.docker.internal:9000                            │
 │   kubectl port-forward svc/minio 9000:9000                      │
 └─────────────────────────────────────────────────────────────────┘
        ▲  http://localhost:8090 (lié à 127.0.0.1 seulement)
```

**Mode conteneur de l'agent.** L'image définit `DEPLOYOPS_RUNTIME=container`, qui change
deux outils (`docker_build` est identique) :

| Outil | Sur la machine (`uv run`) | Dans le conteneur |
|---|---|---|
| `check_prerequisites` | `docker version`, `minikube status`, `minikube start` si besoin | `docker version`, `docker inspect minikube`, puis `kubectl get --raw /readyz` ; **jamais** `minikube start` |
| `load_image` | `minikube image load` | `docker save` envoyé dans le nœud (`docker exec -i minikube ctr … import`), puis contrôle avec `crictl` |

L'import s'adapte au moteur du nœud : `ctr` pour containerd, `docker load` pour docker.
La première version visait le démon Docker de Minikube (port 2376). Elle ne pouvait pas
marcher, car ce Minikube utilise containerd.

`DEPLOYOPS_KUBE_SERVER` remplace l'adresse de l'API écrite dans `kubeconfig-agent`
(`127.0.0.1:<port>`, qui désignerait le conteneur lui-même) par `https://192.168.49.2:8443`.
Le certificat de l'API couvre cette adresse, et seule une URL `https://` est acceptée.

## 3. Le Dockerfile et les 7 règles du cours (S02)

| Règle | Application |
|---|---|
| Image slim épinglée | `python:3.12.16-slim-bookworm`, `uv:0.12.23`, `docker:29.10.2-cli`, kubectl `v1.37.4` |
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
  `env_file: .env` au lancement ; le kubeconfig est monté en lecture seule.
- **Identité Kubernetes limitée** : le conteneur utilise le jeton du ServiceAccount
  `deployops-agent` (8 h). Le RBAC de `k8s/rbac.yaml` s'applique, sans droit `delete`.
- **Durcissement Compose** : `read_only: true` (seul `/tmp` est inscriptible, en tmpfs de 1 Go),
  `cap_drop: ALL`, `no-new-privileges`, `mem_limit: 2g`, `cpus: 2`, `pids_limit: 256`.
- **IHM non exposée au réseau local** : port publié sur `127.0.0.1` uniquement.

**Limite assumée : le socket Docker.** Le conteneur monte `/var/run/docker.sock` pour
construire les images et les copier dans Minikube. Ce socket donne quasiment les pleins
droits sur le Docker de la machine, et `docker exec minikube` un accès root au nœud :
c'est plus large que le RBAC de l'agent, qui ne protège que les appels à l'API Kubernetes.
Ce qui limite le risque :

- le code de l'agent n'exécute que des commandes fixes, sans shell, avec des arguments validés ;
- rien n'est construit ni appliqué sans validation humaine ;
- l'IHM n'est joignable que depuis la machine.

C'est acceptable pour une démonstration locale, pas en production : on utiliserait un
service de build isolé (BuildKit sans root, Kaniko) et un registre d'images.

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

4. Vérifier que `minikube ip` affiche `192.168.49.2` (sinon, renseigner `MINIKUBE_IP` dans `.env`).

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
docker exec deployops-agent-ui docker exec minikube crictl images
```

Résultats attendus :

1. `docker compose ps` : le conteneur est `running`.
2. L'état de santé est `healthy`.
3. `id` renvoie `uid=10001`, pas root.
4. `auth can-i delete pods` répond `no` : le RBAC s'applique bien depuis le conteneur.
5. `crictl images` liste les images du nœud : le conteneur atteint Minikube.

Scan de l'image :

```powershell
trivy image --severity HIGH,CRITICAL --ignore-unfixed deployops/agent-ui:0.1.0
```

## 7. Problèmes fréquents

| Symptôme | Cause et solution |
|---|---|
| `network minikube declared as external, but could not be found` | Le cluster n'a pas été démarré avec le pilote docker : `minikube start`. |
| `bind source path does not exist: …kubeconfig-agent` | Fichier absent : relancer l'étape 2. |
| `permission denied … docker.sock` | Sous Linux : mettre dans `.env` `DOCKER_GID=` suivi du résultat de `stat -c %g /var/run/docker.sock`. |
| `Unauthorized` dans l'IHM | Jeton expiré (8 h) : relancer l'étape 2, puis `docker compose restart`. |
| MinIO injoignable | Le port-forward (étape 3) est arrêté. |
| `x509: certificate is valid for …` | L'adresse du nœud a changé : `minikube ip`, puis `MINIKUBE_IP` dans `.env`. |
