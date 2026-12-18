"""The two default models, how we score them, and how we pick a decision threshold."""
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score, roc_curve
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

from .data import FEATURES, ROOT, SEED, TARGET

MODEL_DIR = ROOT / "models"

# A missed defaulter (we approve, they don't pay) costs far more than a good customer
# we wrongly decline (we lose some interest). 5:1 is a common teaching assumption.
COST_FN = 5.0
COST_FP = 1.0


def _signed_log(x):
    """log1p that keeps the sign, so negative bills (credits) still work. Tames huge amounts."""
    return np.sign(x) * np.log1p(np.abs(x))


def make_logreg():
    """Baseline: scaled, log-transformed features into a logistic regression."""
    return make_pipeline(
        FunctionTransformer(_signed_log),
        StandardScaler(),
        LogisticRegression(max_iter=2000),
    )


# Directions we know in advance. +1: a higher value can never lower the risk; -1: never raise it.
# Forcing these stops the model learning something indefensible, such as "one more late month
# makes you safer", from noise. Features not listed are left free (0).
MONOTONE = {
    **{c: 1 for c in ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6", "MONTHS_LATE", "MAX_DELAY",
                      "EW_MONTHS_LATE", "EW_DELAY_TREND", "bounce_count", "low_balance_days"]},
    **{c: -1 for c in ["PAY_RATIO_1", "PAY_RATIO_AVG", "EW_PAY_RATIO", "bill_on_time_rate"]},
}


def monotone_for(features) -> list[int]:
    return [MONOTONE.get(f, 0) for f in features]


def make_gbm(features=FEATURES):
    """Stronger model: gradient-boosted trees. Kept small so it trains in seconds.
    `features` is the column order the model will be trained on, used for the monotonic constraints."""
    return LGBMClassifier(
        monotone_constraints=monotone_for(features),
        n_estimators=400,
        learning_rate=0.03,
        num_leaves=15,
        min_child_samples=50,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        reg_lambda=1.0,
        random_state=SEED,
        verbose=-1,
    )


def fit(model, train: pd.DataFrame, features=FEATURES):
    model.fit(train[features], train[TARGET])
    return model


def predict_proba(model, df: pd.DataFrame, features=FEATURES) -> np.ndarray:
    return model.predict_proba(df[features])[:, 1]


def ks_statistic(y_true, p) -> float:
    """Kolmogorov-Smirnov: biggest gap between the score curves of defaulters and payers.
    Banks report it next to AUC."""
    fpr, tpr, _ = roc_curve(y_true, p)
    return float(np.max(tpr - fpr))


def evaluate(y_true, p) -> dict:
    return {
        "ROC-AUC": roc_auc_score(y_true, p),
        "PR-AUC": average_precision_score(y_true, p),
        "KS": ks_statistic(y_true, p),
        "Brier": brier_score_loss(y_true, p),
    }


def expected_cost(y_true, p, threshold, cost_fn=COST_FN, cost_fp=COST_FP) -> float:
    decline = p >= threshold
    y = np.asarray(y_true)
    fn = np.sum(~decline & (y == 1))
    fp = np.sum(decline & (y == 0))
    return (cost_fn * fn + cost_fp * fp) / len(y)


def best_threshold(y_true, p, cost_fn=COST_FN, cost_fp=COST_FP) -> float:
    """The cut-off on predicted default probability with the lowest expected cost."""
    grid = np.round(np.arange(0.05, 0.95, 0.01), 2)
    costs = [expected_cost(y_true, p, t, cost_fn, cost_fp) for t in grid]
    return float(grid[int(np.argmin(costs))])


def save(obj, name: str) -> Path:
    MODEL_DIR.mkdir(exist_ok=True)
    path = MODEL_DIR / f"{name}.joblib"
    joblib.dump(obj, path)
    return path


def load(name: str):
    path = MODEL_DIR / f"{name}.joblib"
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run `python -m credit_risk.train` first.")
    return joblib.load(path)
