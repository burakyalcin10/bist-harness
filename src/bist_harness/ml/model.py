"""Logistic regression, baselines and classification metrics (the only ``sklearn`` user)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from bist_harness.ml.dataset import SEED, feature_matrix

THRESHOLD = 0.5


def fit_predict(train: pd.DataFrame, valid: pd.DataFrame) -> np.ndarray:
    """Probability of class 1 for each ``valid`` row, from a model fitted on ``train``."""
    target = train["label"].astype(int)
    if target.nunique() < 2:  # one class in training: nothing to separate
        return np.full(len(valid), float(target.iloc[0]))
    pipeline = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=SEED))
    pipeline.fit(feature_matrix(train).to_numpy(), target.to_numpy())
    return pipeline.predict_proba(feature_matrix(valid).to_numpy())[:, 1]


def baselines(train_labels: pd.Series, n: int, *, seed: int = SEED) -> dict[str, np.ndarray]:
    """``n`` predictions of the majority class and of seeded coin flips at the training
    positive rate."""
    rate = float(train_labels.astype(float).mean())
    rng = np.random.default_rng(seed)
    return {
        "majority": np.full(n, 1 if rate > 0.5 else 0, dtype=int),
        "random": (rng.random(n) < rate).astype(int),
    }


def classification_metrics(y_true, y_pred) -> dict:
    """Accuracy, precision, recall, F1 and ``confusion = [[tn, fp], [fn, tp]]``."""
    truth, guess = np.asarray(y_true).astype(int), np.asarray(y_pred).astype(int)
    return {
        "accuracy": float(accuracy_score(truth, guess)),
        "precision": float(precision_score(truth, guess, zero_division=0)),
        "recall": float(recall_score(truth, guess, zero_division=0)),
        "f1": float(f1_score(truth, guess, zero_division=0)),
        "confusion": confusion_matrix(truth, guess, labels=[0, 1]).tolist(),
    }
