"""FastAPI service for Telco customer churn predictions."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from features import FEATURES


class ChurnRequest(BaseModel):
    """One customer record using the Telco dataset's feature names."""

    model_config = ConfigDict(extra="forbid")

    gender: str
    SeniorCitizen: int = Field(ge=0, le=1)
    Partner: str
    Dependents: str
    tenure: int = Field(ge=0)
    PhoneService: str
    MultipleLines: str
    InternetService: str
    OnlineSecurity: str
    OnlineBackup: str
    DeviceProtection: str
    TechSupport: str
    StreamingTV: str
    StreamingMovies: str
    Contract: str
    PaperlessBilling: str
    PaymentMethod: str
    MonthlyCharges: float = Field(ge=0)
    TotalCharges: float | str


class ChurnResponse(BaseModel):
    churn: bool
    probability: float = Field(ge=0, le=1)


app = FastAPI(title="DeployOps Telco Churn API", version="1.0.0")


@lru_cache(maxsize=1)
def load_model() -> Any:
    model_path = Path(os.getenv("MODEL_PATH", "artifacts/model.joblib"))
    if not model_path.is_file():
        raise FileNotFoundError(f"Trained model not found at {model_path}")
    return joblib.load(model_path)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/predict", response_model=ChurnResponse)
def predict(customer: ChurnRequest) -> ChurnResponse:
    try:
        model = load_model()
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Model is not available") from exc

    values = customer.model_dump()
    if isinstance(values["TotalCharges"], str):
        try:
            values["TotalCharges"] = float(values["TotalCharges"].strip())
        except ValueError:
            values["TotalCharges"] = None
    features = pd.DataFrame([{name: values[name] for name in FEATURES}])
    probability = float(model.predict_proba(features)[0, 1])
    return ChurnResponse(churn=probability >= 0.5, probability=probability)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
