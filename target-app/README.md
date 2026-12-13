# DeployOps target app

`churn-project/` is the healthy machine-learning project used as DeployOps input.
Its submission archive is `churn-project.zip`; it contains only source files and
the public Telco churn CSV, never the locally trained model or virtualenv.

## Run the healthy project locally

From `churn-project/`, create a Python 3.12 environment, install
`requirements-train.txt` and `requirements-api.txt`, then run:

```powershell
python train.py
$env:MODEL_PATH = "artifacts/model.joblib"
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Use `sample_request.json` with `POST /predict`; `GET /health` is the Kubernetes
probe endpoint. After submission, DeployOps should generate Dockerfiles,
Kubernetes resources, and a CI workflow under `.deployops-generated/` inside its
isolated extracted copy.

## Fault scenarios

The acceptance scenarios and their expected Kubernetes symptoms are documented
in [`variants/README.md`](variants/README.md). They are intentionally separate
from the healthy archive so the default end-to-end run remains reproducible.
