"""Fairness audit: does the model treat groups (by sex, age, education, marriage) differently?

The model never sees these columns. We only join them back afterwards to check outcomes,
because a model can still be unfair through proxies (e.g. credit limit tracks age).
"""
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score


def group_report(y_true, p, groups: pd.Series, threshold: float) -> pd.DataFrame:
    """One row per group with the numbers a fairness reviewer asks for.

    approval_rate  share of the group we approve (we approve when p < threshold)
    tpr            of the people who really defaulted, share we caught (declined)
    fpr            of the people who really paid, share we wrongly declined
    auc            how well the score ranks people inside this group
    """
    df = pd.DataFrame({"y": np.asarray(y_true), "p": np.asarray(p), "g": np.asarray(groups)})
    df["decline"] = df["p"] >= threshold
    rows = []
    for g, d in df.groupby("g", observed=True):
        payers, defaulters = d[d.y == 0], d[d.y == 1]
        rows.append({
            "group": g,
            "n": len(d),
            "default_rate": d.y.mean(),
            "approval_rate": 1 - d.decline.mean(),
            "tpr": defaulters.decline.mean() if len(defaulters) else np.nan,
            "fpr": payers.decline.mean() if len(payers) else np.nan,
            "auc": roc_auc_score(d.y, d.p) if d.y.nunique() == 2 else np.nan,
            "mean_score": d.p.mean(),
        })
    return pd.DataFrame(rows).set_index("group").sort_values("n", ascending=False)


def summary(report: pd.DataFrame, min_n: int = 200) -> dict:
    """Headline gaps across groups with at least `min_n` people (tiny groups give noisy rates).

    disparate_impact  lowest approval rate / highest approval rate. US lending practice
                      (the "four-fifths rule") flags anything below 0.8.
    equal_opportunity_gap  biggest difference in false decline rate (fpr) between groups:
                      are good payers in one group declined more often than in another?
    """
    report = report[report["n"] >= min_n] if (report["n"] >= min_n).sum() >= 2 else report
    ar = report["approval_rate"]
    return {
        "disparate_impact": float(ar.min() / ar.max()) if ar.max() > 0 else np.nan,
        "approval_gap": float(ar.max() - ar.min()),
        "equal_opportunity_gap": float(report["fpr"].max() - report["fpr"].min()),
        "tpr_gap": float(report["tpr"].max() - report["tpr"].min()),
        "auc_gap": float(report["auc"].max() - report["auc"].min()),
    }


def flag(s: dict, di_floor: float = 0.8, fpr_gap_ceiling: float = 0.05) -> list[str]:
    """Plain-language warnings for a summary."""
    out = []
    if s["disparate_impact"] < di_floor:
        out.append(f"Disparate impact {s['disparate_impact']:.2f} is below the {di_floor} rule of thumb.")
    if s["equal_opportunity_gap"] > fpr_gap_ceiling:
        out.append(
            f"Good payers in one group are wrongly declined {s['equal_opportunity_gap'] * 100:.1f} percentage "
            "points more often than in another."
        )
    return out


def group_thresholds(y_true, p, groups: pd.Series, target_fpr: float) -> dict:
    """A mitigation to discuss, not to ship blindly: per-group thresholds that give every
    group the same false decline rate. In many countries using a protected attribute at
    decision time is itself illegal, which is why the notebook treats this as a what-if."""
    df = pd.DataFrame({"y": np.asarray(y_true), "p": np.asarray(p), "g": np.asarray(groups)})
    out = {}
    for g, d in df.groupby("g", observed=True):
        payer_scores = np.sort(d.loc[d.y == 0, "p"].to_numpy())
        if len(payer_scores) == 0:
            continue
        # the score above which only target_fpr of payers fall
        out[g] = float(np.quantile(payer_scores, 1 - target_fpr))
    return out
