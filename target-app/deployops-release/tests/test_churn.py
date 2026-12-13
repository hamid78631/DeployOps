from pathlib import Path

import pandas as pd

from train import train


def test_training_writes_loadable_model_and_api_predicts(tmp_path, monkeypatch):
    source = Path("data/telco_churn.csv")
    model_path = tmp_path / "model.joblib"
    metrics = train(source, model_path)
    assert model_path.is_file()
    assert 0 <= metrics["accuracy"] <= 1
    assert 0 <= metrics["roc_auc"] <= 1

    monkeypatch.setenv("MODEL_PATH", str(model_path))
    from app import ChurnRequest, load_model, predict

    load_model.cache_clear()
    from features import FEATURES
    row = pd.read_csv(source).iloc[0][FEATURES].to_dict()
    row["SeniorCitizen"] = int(row["SeniorCitizen"])
    result = predict(ChurnRequest(**row))
    assert isinstance(result.churn, bool)
    assert 0 <= result.probability <= 1
    load_model.cache_clear()


def test_health_endpoint():
    from app import health

    assert health() == {"status": "ok"}