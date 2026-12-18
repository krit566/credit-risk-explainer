"""Ethics checks you can run, not just write about.

Each function answers one question from ETHICS.md and returns plain numbers, so the
notebook, the dashboard and the tests all show the same result.
"""
import numpy as np
import pandas as pd
from sklearn.model_selection import cross_val_predict
from sklearn.metrics import roc_auc_score

from .data import FEATURES, SENSITIVE, age_band
from .fairness import group_report


def proxy_check(df: pd.DataFrame, features=FEATURES, seed: int = 0) -> pd.DataFrame:
    """Can the model's own features predict each sensitive attribute?

    We train a small model to guess the attribute from FEATURES. AUC near 0.5 means the
    features carry almost no trace of it; well above 0.5 means some features act as a proxy,
    so dropping the column did not remove its influence.
    """
    from lightgbm import LGBMClassifier

    targets = {
        "SEX (female)": df["SEX"] == 2,
        "AGE (under 25)": df["AGE"] < 25,
        "EDUCATION (graduate school)": df["EDUCATION"] == 1,
        "MARRIAGE (married)": df["MARRIAGE"] == 1,
    }
    rows = []
    for name, y in targets.items():
        clf = LGBMClassifier(n_estimators=150, num_leaves=15, learning_rate=0.05, random_state=seed, verbose=-1)
        p = cross_val_predict(clf, df[features], y.astype(int), cv=3, method="predict_proba")[:, 1]
        auc = roc_auc_score(y, p)
        clf.fit(df[features], y.astype(int))
        top = pd.Series(clf.booster_.feature_importance("gain"), index=features).idxmax()
        rows.append({"attribute": name, "proxy_auc": auc, "strongest_proxy": top,
                     "verdict": "strong proxy" if auc >= 0.7 else "some proxy" if auc >= 0.6 else "weak"})
    return pd.DataFrame(rows).set_index("attribute")


def k_anonymity(df: pd.DataFrame, quasi=("SEX", "EDUCATION", "MARRIAGE", "AGE"), k: int = 5,
                band_age: bool = False) -> dict:
    """Could someone be re-identified from a combination of ordinary attributes?

    Count people per combination of quasi-identifiers. Anyone in a group smaller than k
    is at risk. Banding age (25-34 instead of 29) is the usual fix.
    """
    d = df[list(quasi)].copy()
    if band_age and "AGE" in d:
        d["AGE"] = age_band(d["AGE"]).astype(str)
    sizes = d.groupby(list(quasi), observed=True).size()
    at_risk = sizes[sizes < k].sum()
    return {"groups": int(len(sizes)), "smallest_group": int(sizes.min()),
            "people_at_risk": int(at_risk), "share_at_risk": float(at_risk / len(d)), "k": k}


def equalized_odds_difference(y_true, p, groups, threshold: float, min_n: int = 200) -> float:
    """The larger of the TPR gap and the FPR gap across groups (Fairlearn's definition).
    The plan's flag: above 0.1 goes in the report with an explanation."""
    r = group_report(y_true, p, groups, threshold)
    r = r[r["n"] >= min_n] if (r["n"] >= min_n).sum() >= 2 else r
    return float(max(r["tpr"].max() - r["tpr"].min(), r["fpr"].max() - r["fpr"].min()))


def monotonic_check(model, df: pd.DataFrame, feature: str, direction: int = 1, n: int = 300,
                    step: float = 1.0, features=FEATURES, seed: int = 0) -> float:
    """Share of sampled customers whose risk moves the wrong way when `feature` goes up by `step`.
    0.0 means the model always respects the rule (e.g. one more month late never lowers risk)."""
    s = df.sample(min(n, len(df)), random_state=seed)
    up = s.copy()
    up[feature] = up[feature] + step
    p0 = model.predict_proba(s[features])[:, 1]
    p1 = model.predict_proba(up[features])[:, 1]
    wrong = (p1 < p0 - 1e-9) if direction > 0 else (p1 > p0 + 1e-9)
    return float(np.mean(wrong))


def letter_inputs_are_clean(facts: dict) -> bool:
    """The LLM only ever gets reasons and steps: no sensitive or identifying field."""
    allowed = {"lang", "reasons", "steps"}
    return set(facts) <= allowed and not any(c in str(facts) for c in SENSITIVE)
