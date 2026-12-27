"""Turn a lender's scored customers into a model check: accuracy, fairness and decline reasons.

The web screen (web/src/engine.ts) does the same calculation inside the lender's browser, so the file never leaves
their computer. This Python version is the reference: tests on both sides compare against the same expected report.

The result holds totals only, never a customer row. Everything that depends on the approval cut-off is worked out
for every cut-off from 0.01 to 0.99, so the screen can move the cut-off without sending the file again.
"""
import io

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from .data import age_band
from .models import evaluate

CUTOFFS = np.arange(1, 100) / 100
MIN_ROWS, MAX_ROWS = 500, 200_000
MIN_EACH_OUTCOME = 30
MIN_GROUP = 200          # smaller groups give noisy rates and could point to individuals, so only their size is shown
MAX_GROUPS = 12          # per column
MAX_REASONS = 50         # more than this looks like free text, which may hold personal details


class BadUpload(ValueError):
    """The file cannot be used. The message is safe to show: it never quotes a value from the file."""


def read_upload(data: bytes, outcome: str, score: str, groups: list[str], reasons: list[str]) -> pd.DataFrame:
    """Read only the chosen columns, as text, and check them."""
    wanted = [outcome, score, *groups, *reasons]
    if len(set(wanted)) != len(wanted):
        raise BadUpload("Each column can only be used once.")
    try:
        df = pd.read_csv(io.BytesIO(data), dtype=str, usecols=lambda c: c in wanted, encoding="utf-8-sig")
    except (ValueError, UnicodeDecodeError) as err:       # pandas parser errors are ValueErrors
        raise BadUpload("This does not look like a CSV file saved as UTF-8.") from err
    missing = [c for c in wanted if c not in df.columns]
    if missing:
        raise BadUpload(f"The file has no column called: {', '.join(missing)}.")
    if not MIN_ROWS <= len(df) <= MAX_ROWS:
        raise BadUpload(f"The file has {len(df):,} customers. Use between {MIN_ROWS:,} and {MAX_ROWS:,}.")

    y = pd.to_numeric(df[outcome], errors="coerce")
    if not y.isin([0, 1]).all():
        raise BadUpload(f"Every value in '{outcome}' must be 1 (did not pay) or 0 (paid).")
    if min((y == 1).sum(), (y == 0).sum()) < MIN_EACH_OUTCOME:
        raise BadUpload(f"The file needs at least {MIN_EACH_OUTCOME} customers who paid and {MIN_EACH_OUTCOME} who did not.")
    p = pd.to_numeric(df[score], errors="coerce")
    if not p.between(0, 1).all():
        raise BadUpload(f"Every value in '{score}' must be a risk between 0 and 1, for example 0.18 for 18%.")
    df[outcome], df[score] = y.astype(int), p
    for col in groups:
        df[col] = _group_labels(df[col], col)
    if reasons and pd.unique(df[reasons].to_numpy().ravel()).size > MAX_REASONS + 1:      # +1 for empty cells
        raise BadUpload(f"The reason columns hold more than {MAX_REASONS} different reasons. Use short, fixed reasons.")
    return df


def _group_labels(values: pd.Series, name: str) -> pd.Series:
    if values.nunique() > MAX_GROUPS:
        ages = pd.to_numeric(values, errors="coerce")
        if "age" in name.lower() and ages.dropna().between(0, 130).all() and ages.notna().any():
            values = age_band(ages).astype(object)
        else:
            raise BadUpload(f"'{name}' has more than {MAX_GROUPS} different values. Use a column with a few groups.")
    return values.astype(object).where(values.notna(), "Not given")


def _declined_at_each_cutoff(p: np.ndarray) -> np.ndarray:
    """How many of these scores are at or above each cut-off."""
    return len(p) - np.searchsorted(np.sort(p), CUTOFFS, side="left")


def _calibration(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict]:
    """Ten equal-sized slices of customers, from lowest to highest predicted risk."""
    slices = np.array_split(np.argsort(p, kind="stable"), bins)
    return [{"predicted": float(p[i].mean()), "actual": float(y[i].mean()), "n": len(i)} for i in slices]


def _group_table(y: np.ndarray, p: np.ndarray, labels: pd.Series) -> list[dict]:
    out = []
    for name, n in labels.value_counts().items():
        row = {"name": str(name), "n": int(n)}
        mask = (labels == name).to_numpy()
        payers = p[mask & (y == 0)]
        if n >= MIN_GROUP and len(payers):
            row["approval_rate"] = (1 - _declined_at_each_cutoff(p[mask]) / n).round(5).tolist()
            row["wrongly_declined_rate"] = (_declined_at_each_cutoff(payers) / len(payers)).round(5).tolist()
        out.append(row)
    return out


def _reason_table(df: pd.DataFrame, p: np.ndarray, reasons: list[str]) -> list[dict]:
    """For each reason, how many declined customers were given it, at each cut-off."""
    names = pd.unique(df[reasons].to_numpy().ravel())
    return [{"reason": str(r), "declined": _declined_at_each_cutoff(p[(df[reasons] == r).any(axis=1).to_numpy()]).tolist()}
            for r in names if pd.notna(r)]


def build(df: pd.DataFrame, outcome: str, score: str, groups: list[str], reasons: list[str]) -> dict:
    y, p = df[outcome].to_numpy(), df[score].to_numpy(float)
    scores = evaluate(y, p)
    edges = np.linspace(0, 1, 21)
    return {
        "rows": len(df),
        "default_rate": float(y.mean()),
        "metrics": {"auc": float(roc_auc_score(y, p)), "ks": float(scores["KS"]), "brier": float(scores["Brier"])},
        "calibration": _calibration(y, p),
        "histogram": {"paid": np.histogram(p[y == 0], edges)[0].tolist(),
                      "defaulted": np.histogram(p[y == 1], edges)[0].tolist()},
        "cutoffs": CUTOFFS.tolist(),
        "declined": _declined_at_each_cutoff(p).tolist(),
        "wrongly_declined": _declined_at_each_cutoff(p[y == 0]).tolist(),
        "missed_defaulters": (int(y.sum()) - _declined_at_each_cutoff(p[y == 1])).tolist(),
        "groups": [{"column": c, "groups": _group_table(y, p, df[c])} for c in groups],
        "reasons": _reason_table(df, p, reasons) if reasons else [],
        "min_group": MIN_GROUP,
    }
