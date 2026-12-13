"""Train a reproducible Telco churn classifier from the supplied CSV."""

from __future__ import annotations

import os
from pathlib import Path

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from features import CATEGORICAL_FEATURES, FEATURES, NUMERIC_FEATURES


def train(data_path: Path, model_path: Path) -> dict[str, float]:
    """Fit the model, save the full preprocessing pipeline, and report metrics."""

    frame = pd.read_csv(data_path)
    required = set(FEATURES + ["Churn"])
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"Dataset is missing required columns: {missing}")

    frame = frame.loc[frame["Churn"].isin(["Yes", "No"])].copy()
    frame["Churn"] = frame["Churn"].map({"No": 0, "Yes": 1}).astype(int)
    for column in NUMERIC_FEATURES:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    numeric_pipeline = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    categorical_pipeline = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore")),
        ]
    )
    preprocessing = ColumnTransformer(
        [
            ("numeric", numeric_pipeline, NUMERIC_FEATURES),
            ("categorical", categorical_pipeline, CATEGORICAL_FEATURES),
        ]
    )
    model = Pipeline(
        [
            ("preprocessing", preprocessing),
            ("classifier", LogisticRegression(max_iter=1000, random_state=42)),
        ]
    )

    x_train, x_test, y_train, y_test = train_test_split(
        frame[FEATURES],
        frame["Churn"],
        test_size=0.2,
        random_state=42,
        stratify=frame["Churn"],
    )
    model.fit(x_train, y_train)

    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_path)
    predictions = model.predict(x_test)
    probabilities = model.predict_proba(x_test)[:, 1]
    return {
        "accuracy": float(accuracy_score(y_test, predictions)),
        "roc_auc": float(roc_auc_score(y_test, probabilities)),
        "training_rows": float(len(x_train)),
        "test_rows": float(len(x_test)),
    }


if __name__ == "__main__":
    data = Path(os.getenv("DATA_PATH", "data/telco_churn.csv"))
    model_file = Path(os.getenv("MODEL_PATH", "artifacts/model.joblib"))
    print(train(data, model_file))
