# DeployOps churn example

Reproducible Telco churn ML input project and reviewed deployment artifacts for Phase 4. The public dataset is the IBM Telco Customer Churn sample. Training creates `artifacts/model.joblib`; the FastAPI service exposes `GET /health` and `POST /predict`.

## Contents

- `train.py`, `features.py`, `data/telco_churn.csv`: model training and input data.
- `app.py`, `requirements-api.txt`: prediction API.
- `Dockerfile.train`, `Dockerfile.app`: separate non-root, pinned Python 3.12 images.
- `k8s/model-pvc.yaml`, `k8s/job-training.yaml`, `k8s/app-deployment.yaml`, `k8s/app-service.yaml`: namespaced resources.
- `.github/workflows/deployops.yml`: tests and local image builds only; it never pushes or applies.

## Local run

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-train.txt -r requirements-api.txt pytest
python train.py
$env:MODEL_PATH = "artifacts/model.joblib"
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Send `sample_request.json` to `/predict`. Model training output is at `artifacts/model.joblib`.

## Build images from this directory

```powershell
docker build -f Dockerfile.train -t deployops/training:latest .
docker build -f Dockerfile.app -t deployops/app:latest .
```

## Kubernetes sequence

All four manifests passed `kubectl apply --dry-run=server` on 2026-12-12. They were applied to `deployops-target` on 2026-12-13: the PVC bound, the training Job completed, and the API Deployment rolled out. `GET /health` and `POST /predict` were verified through a temporary port-forward. Apply the PVC first, wait for the training Job, then apply the API Deployment and Service; both workloads use the same RWO claim and must not run concurrently.

## Tests

```powershell
pytest -q
```
