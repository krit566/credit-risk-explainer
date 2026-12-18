"""Early warning: flag customers months before they default, using only older history.

The main model uses all 6 months (April to September) to predict October.
Here we pretend it is the end of June: we only know April, May and June, and we ask
"who will default in October?". That is about 4 months of warning, enough time for a
reminder, a payment plan or a lower limit.

The watchlist is ranked risk, not a yes/no decision: the collections team works down
it from the top, as far as they have capacity.
"""
import numpy as np
import pandas as pd

# Months we are allowed to see at the end of June (index 4..6 = June, May, April)
EW_PAY = ["PAY_4", "PAY_5", "PAY_6"]
EW_BILL = ["BILL_AMT4", "BILL_AMT5", "BILL_AMT6"]
EW_PAYAMT = ["PAY_AMT4", "PAY_AMT5", "PAY_AMT6"]
EW_RAW = ["LIMIT_BAL"] + EW_PAY + EW_BILL + EW_PAYAMT
EW_TREND = ["EW_UTIL", "EW_UTIL_TREND", "EW_DELAY_TREND", "EW_PAY_RATIO", "EW_MONTHS_LATE", "EW_BILL_GROWTH"]
EW_FEATURES = EW_RAW + EW_TREND


def add_trend_features(df: pd.DataFrame) -> pd.DataFrame:
    """Direction matters as much as level: a balance climbing fast is a warning sign."""
    df = df.copy()
    limit = df["LIMIT_BAL"].clip(lower=1)
    delay = df[EW_PAY].clip(lower=0)
    df["EW_UTIL"] = df["BILL_AMT4"] / limit                                   # June utilisation
    df["EW_UTIL_TREND"] = (df["BILL_AMT4"] - df["BILL_AMT6"]) / limit          # June minus April
    df["EW_DELAY_TREND"] = delay["PAY_4"] - delay["PAY_6"]                     # getting later or earlier?
    paid = df["PAY_AMT4"] + df["PAY_AMT5"]                                     # paid in Jun+May for May+Apr bills
    billed = (df["BILL_AMT5"] + df["BILL_AMT6"]).clip(lower=1)
    df["EW_PAY_RATIO"] = np.clip(paid / billed, 0, 1)
    df["EW_MONTHS_LATE"] = (delay > 0).sum(axis=1)
    df["EW_BILL_GROWTH"] = np.clip(
        (df["BILL_AMT4"] - df["BILL_AMT6"]) / df["BILL_AMT6"].abs().clip(lower=1000), -5, 5)
    return df


def currently_clean(df: pd.DataFrame) -> pd.Series:
    """Customers with no late payment April to June: the ones a simple rule would never flag."""
    return (df[EW_PAY] <= 0).all(axis=1)


def watchlist_metrics(y_true, p, top_share: float = 0.10) -> dict:
    """If we can only call the riskiest `top_share` of customers, how many defaulters do we reach?"""
    y = np.asarray(y_true)
    n_top = max(1, int(len(y) * top_share))
    top = np.argsort(-np.asarray(p))[:n_top]
    precision = y[top].mean()
    base = y.mean()
    return {
        "watchlist_size": n_top,
        "precision": float(precision),            # share of the watchlist that really defaults
        "recall": float(y[top].sum() / max(y.sum(), 1)),  # share of all defaulters we reach
        "lift": float(precision / base) if base else np.nan,
        "base_rate": float(base),
    }


def build_watchlist(df: pd.DataFrame, p, top_share: float = 0.10) -> pd.DataFrame:
    out = df[["LIMIT_BAL", "EW_UTIL", "EW_UTIL_TREND", "EW_DELAY_TREND", "EW_PAY_RATIO"]].copy()
    out["risk"] = p
    out = out.sort_values("risk", ascending=False)
    return out.head(max(1, int(len(df) * top_share)))
