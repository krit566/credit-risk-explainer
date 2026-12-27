"""Load and clean the UCI credit card default data.

Everything else in the project starts from `load_clean()` and `split()`,
so every notebook sees exactly the same rows and the same train/test split.
"""
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = ROOT / "data" / "credit.csv"
SEED = 42

# Columns we audit for fairness but never give to the model
SENSITIVE = ["SEX", "EDUCATION", "MARRIAGE", "AGE"]
TARGET = "default"

PAY_STATUS = ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]  # Sep back to Apr
BILLS = [f"BILL_AMT{i}" for i in range(1, 7)]
PAYMENTS = [f"PAY_AMT{i}" for i in range(1, 7)]
RAW_FEATURES = ["LIMIT_BAL"] + PAY_STATUS + BILLS + PAYMENTS

# A few summary features that a credit analyst would compute by hand
ENGINEERED = ["UTIL_1", "UTIL_AVG", "PAY_RATIO_1", "PAY_RATIO_AVG", "MONTHS_LATE", "MAX_DELAY"]
FEATURES = RAW_FEATURES + ENGINEERED

# Readable labels for the sensitive codes (from the UCI data description)
LABELS = {
    "SEX": {1: "Male", 2: "Female"},
    "EDUCATION": {1: "Graduate school", 2: "University", 3: "High school", 4: "Other"},
    "MARRIAGE": {1: "Married", 2: "Single", 3: "Other"},
}


SOURCE_URL = "https://archive.ics.uci.edu/static/public/350/data.csv"


def download(path: Path = DATA_PATH, source: str = SOURCE_URL) -> None:
    """Fetch the data from UCI and save it with readable column names, as notebook 01 does.
    Used by the hosted game, which starts without a data folder."""
    df = pd.read_csv(source).drop(columns="ID")
    if df.shape != (30000, 24):
        raise ValueError(f"Unexpected data from UCI: {df.shape}")
    df.columns = RAW_FEATURES[:1] + SENSITIVE + RAW_FEATURES[1:] + [TARGET]
    path.parent.mkdir(exist_ok=True)
    part = path.with_suffix(".part")          # so a broken download never looks like a finished one
    df.to_csv(part, index=False)
    part.replace(path)


def load_raw(path: Path = DATA_PATH) -> pd.DataFrame:
    if not Path(path).exists():
        raise FileNotFoundError(
            f"{path} not found. Run notebooks/01_data.ipynb first to download the data."
        )
    return pd.read_csv(path)


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Fix the undocumented codes and add engineered features."""
    df = df.copy()
    # EDUCATION 0, 5, 6 and MARRIAGE 0 are not in the data description: fold them into "Other"
    # (skipped when they are absent, e.g. the app's self-check never asks for them)
    if "EDUCATION" in df:
        df["EDUCATION"] = df["EDUCATION"].replace({0: 4, 5: 4, 6: 4})
    if "MARRIAGE" in df:
        df["MARRIAGE"] = df["MARRIAGE"].replace({0: 3})
    # PAY_x uses -2 (no consumption) and -1 (paid in full) and 0 (revolving, paid minimum).
    # For "how late" we only care about positive values, so clip at 0 there.
    delay = df[PAY_STATUS].clip(lower=0)

    limit = df["LIMIT_BAL"].clip(lower=1)
    df["UTIL_1"] = df["BILL_AMT1"] / limit                      # how much of the limit is used now
    df["UTIL_AVG"] = df[BILLS].mean(axis=1) / limit
    # Share of last month's bill that was paid this month (BILL_AMT2 is paid by PAY_AMT1)
    df["PAY_RATIO_1"] = _safe_ratio(df["PAY_AMT1"], df["BILL_AMT2"])
    df["PAY_RATIO_AVG"] = np.mean(
        [_safe_ratio(df[f"PAY_AMT{i}"], df[f"BILL_AMT{i + 1}"]) for i in range(1, 6)], axis=0
    )
    df["MONTHS_LATE"] = (delay > 0).sum(axis=1)                 # in how many of 6 months were they late
    df["MAX_DELAY"] = delay.max(axis=1)                          # worst delay in months
    return df


def _safe_ratio(paid: pd.Series, bill: pd.Series) -> np.ndarray:
    """Paid / bill, capped to [0, 1]. A bill of 0 or less counts as fully paid."""
    bill = bill.astype(float)
    ratio = np.where(bill > 0, paid / bill.where(bill > 0, 1), 1.0)
    return np.clip(ratio, 0, 1)


def load_clean(path: Path = DATA_PATH) -> pd.DataFrame:
    return clean(load_raw(path))


def split(df: pd.DataFrame, test_size: float = 0.25):
    """Stratified split so train and test both have about 22% defaulters."""
    train, test = train_test_split(df, test_size=test_size, stratify=df[TARGET], random_state=SEED)
    return train.reset_index(drop=True), test.reset_index(drop=True)


def age_band(age: pd.Series) -> pd.Series:
    return pd.cut(age, bins=[0, 25, 35, 45, 60, 200], labels=["<25", "25-34", "35-44", "45-59", "60+"],
                  right=False)


def readable_groups(df: pd.DataFrame) -> pd.DataFrame:
    """Sensitive columns as readable text, for fairness tables and charts."""
    out = pd.DataFrame(index=df.index)
    for col, mapping in LABELS.items():
        out[col] = df[col].map(mapping).fillna("Other")
    out["AGE"] = age_band(df["AGE"]).astype(str)
    return out
