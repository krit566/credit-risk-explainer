"""A small fake dataset with the same columns as data/credit.csv, so tests run without downloading."""
import numpy as np
import pandas as pd
import pytest

from credit_risk.data import BILLS, PAY_STATUS, PAYMENTS, clean


def fake_credit(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    risk = rng.normal(0, 1, n)
    df = pd.DataFrame({
        "LIMIT_BAL": rng.choice([20000, 50000, 100000, 200000, 500000], n),
        "SEX": rng.integers(1, 3, n), "EDUCATION": rng.integers(0, 7, n),
        "MARRIAGE": rng.integers(0, 4, n), "AGE": rng.integers(21, 75, n),
    })
    for c in PAY_STATUS:
        df[c] = np.clip(np.round(risk + rng.normal(0, 1, n)), -2, 8).astype(int)
    for i, c in enumerate(BILLS):
        df[c] = np.round(df["LIMIT_BAL"] * np.clip(0.4 + 0.2 * risk + rng.normal(0, 0.2, n), -0.1, 1.2))
    for c in PAYMENTS:
        df[c] = np.round(np.abs(df["BILL_AMT2"] * np.clip(0.3 - 0.2 * risk + rng.normal(0, 0.1, n), 0, 1)))
    df["default"] = (rng.random(n) < 1 / (1 + np.exp(-(-1.4 + 1.3 * risk)))).astype(int)
    return df


@pytest.fixture(scope="session")
def credit():
    return clean(fake_credit())
