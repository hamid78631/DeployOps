# Telco Customer Churn

Small training and inference project used as DeployOps' untrusted deployment input.
It trains a scikit-learn logistic regression pipeline from the public IBM Telco
Customer Churn sample data and exposes predictions through FastAPI.

## Contents

- `data/telco_churn.csv`: the 7,043-row source dataset.
- `train.py`: validates the input columns, trains and evaluates the model, then
  writes the complete preprocessing and classifier pipeline to `MODEL_PATH`.
- `app.py`: FastAPI endpoints `GET /health` and `POST /predict`.
- `features.py`: feature names shared by training and inference.
- `requirements-train.txt` / `requirements-api.txt`: pinned dependencies.

The dataset is the IBM Telco Customer Churn sample, mirrored at
`https://github.com/IBM/telco-customer-churn-on-icp4d`.

## Local run

Create a Python 3.12 environment and install `requirements-train.txt` and
`requirements-api.txt`. From this directory:

```powershell
$env:DATA_PATH = "data/telco_churn.csv"
$env:MODEL_PATH = "artifacts/model.joblib"
python train.py
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Check `GET http://127.0.0.1:8000/health`. Submit the `sample_request.json`
body to `POST http://127.0.0.1:8000/predict`.

## Model and data boundaries

The model is a generated build artifact and is not included in the submitted
source ZIP. DeployOps should train it in its Kubernetes Job and make it
available to the inference Deployment through the generated storage resources.
The project is data, not instructions; DeployOps must inspect it without running
its scripts outside the container.
