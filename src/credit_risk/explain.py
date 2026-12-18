"""Why did the model decline someone, and what would have changed the decision?

Two tools:
- SHAP: splits one prediction into a push from each feature (up = riskier, down = safer).
- Counterfactuals: the smallest realistic change that flips a decline into an approval.
"""
import warnings
from itertools import product

import numpy as np
import pandas as pd
import shap

from .data import BILLS, FEATURES, PAY_STATUS, PAYMENTS, RAW_FEATURES, SENSITIVE, clean

MONTHS = ["September", "August", "July", "June", "May", "April"]
MONTH_OF = {**{c: m for c, m in zip(PAY_STATUS, MONTHS)},
            **{c: m for c, m in zip(BILLS, MONTHS)},
            **{c: m for c, m in zip(PAYMENTS, MONTHS)}}


def make_explainer(gbm):
    return shap.TreeExplainer(gbm)


def shap_values(explainer, X: pd.DataFrame) -> np.ndarray:
    """SHAP values in log-odds for the 'default' class, one row per applicant."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)   # shap's notice about LightGBM output format
        sv = explainer.shap_values(X[FEATURES])
    if isinstance(sv, list):          # older shap returns [class0, class1]
        sv = sv[1]
    if sv.ndim == 3:                  # some versions return (n, features, classes)
        sv = sv[:, :, 1]
    return sv


def describe(feature: str, value: float) -> str:
    """Turn one feature value into a sentence a customer understands."""
    if feature in PAY_STATUS:
        m = MONTH_OF[feature]
        if value >= 1:
            return f"Your {m} payment was {int(value)} month{'s' if value > 1 else ''} late"
        if value == -1:
            return f"You paid your {m} bill in full"
        if value <= -2:
            return f"You had no card spending in {m}"
        return f"In {m} you paid at least the minimum on time"
    if feature == "MAX_DELAY":
        return f"Your longest payment delay in the last 6 months was {int(value)} month{'s' if value != 1 else ''}"
    if feature == "MONTHS_LATE":
        return f"You paid late in {int(value)} of the last 6 months"
    if feature == "UTIL_1":
        return f"Your September bill used {value:.0%} of your credit limit"
    if feature == "UTIL_AVG":
        return f"Over 6 months your bills averaged {value:.0%} of your credit limit"
    if feature == "PAY_RATIO_1":
        return f"In September you paid {value:.0%} of the previous bill"
    if feature == "PAY_RATIO_AVG":
        return f"On average you paid {value:.0%} of each bill"
    if feature == "LIMIT_BAL":
        return f"Your credit limit is NT${value:,.0f}"
    if feature in BILLS:
        return f"Your {MONTH_OF[feature]} bill was NT${value:,.0f}"
    if feature in PAYMENTS:
        return f"You paid NT${value:,.0f} in {MONTH_OF[feature]}"
    return f"{feature} = {value}"


def top_reasons(row: pd.Series, sv_row: np.ndarray, k: int = 3) -> list[dict]:
    """The k features that pushed this applicant's risk up the most."""
    order = np.argsort(-sv_row)
    reasons = []
    for i in order:
        if sv_row[i] <= 0 or len(reasons) == k:
            break
        f = FEATURES[i]
        reasons.append({"feature": f, "value": float(row[f]), "impact": float(sv_row[i]),
                        "text": describe(f, row[f])})
    return reasons


def top_strengths(row: pd.Series, sv_row: np.ndarray, k: int = 3) -> list[dict]:
    """The k features that pulled this applicant's risk down the most (what they do well)."""
    out = []
    for i in np.argsort(sv_row):
        if sv_row[i] >= 0 or len(out) == k:
            break
        f = FEATURES[i]
        out.append({"feature": f, "value": float(row[f]), "impact": float(sv_row[i]), "text": describe(f, row[f])})
    return out


# ---------- counterfactuals ----------
# Each action is something the customer can actually do, at a few effort levels.
# Things they cannot change (age, sex, education, marriage, credit limit, old history) are never touched.
ACTIONS = {
    "on_time_months": [0, 3, 6],              # pay on time for the next N months, then re-apply
    "bring_current": [0, 1],                  # 1 = clear the overdue amount so the latest status is "on time"
    "cut_balance": [0, 0.25, 0.5],            # reduce the current bill by this share
    "pay_more": [0, 0.5, 1.0],                # pay at least this share of the previous bill
}


def apply_actions(raw: pd.Series, on_time_months=0, bring_current=0, cut_balance=0.0, pay_more=0.0) -> pd.Series:
    r = raw.copy()
    if on_time_months:
        # Slide the 6-month window forward: the newest k months are on time (status 0),
        # with the same bill as now and at least the minimum (10%) paid. Older months shift back.
        k = on_time_months
        for cols in (PAY_STATUS, BILLS, PAYMENTS):
            old = [r[c] for c in cols]
            new = {PAY_STATUS[0]: 0, BILLS[0]: r["BILL_AMT1"], PAYMENTS[0]: max(r["PAY_AMT1"], 0.1 * r["BILL_AMT1"])}
            filler = new[cols[0]]
            shifted = [filler] * k + old[: len(cols) - k]
            for c, v in zip(cols, shifted):
                r[c] = v
    if bring_current:
        r["PAY_0"] = min(r["PAY_0"], 0)
    if cut_balance:
        r["BILL_AMT1"] = r["BILL_AMT1"] * (1 - cut_balance)
    if pay_more:
        r["PAY_AMT1"] = max(r["PAY_AMT1"], pay_more * max(r["BILL_AMT2"], 0))
    return r


def _effort(on_time_months, bring_current, cut_balance, pay_more) -> float:
    # rough "how hard is this for the customer" score, used to pick the easiest fix.
    # Waiting months costs time, so 3 on-time months counts about as much as clearing the overdue amount.
    return 0.4 * on_time_months + 1.0 * bring_current + 2.0 * cut_balance + 1.0 * pay_more


def counterfactual(model, raw: pd.Series, threshold: float) -> dict | None:
    """Try every combination of actions, keep the ones that get the risk under the threshold,
    and return the easiest. Returns None if nothing in the grid is enough."""
    keep = [c for c in RAW_FEATURES + SENSITIVE if c in raw.index]
    base = raw[keep]
    candidates = []
    combos = list(product(*ACTIONS.values()))
    rows = [apply_actions(base, *c) for c in combos]
    X = clean(pd.DataFrame(rows))
    probs = model.predict_proba(X[FEATURES])[:, 1]
    for combo, p in zip(combos, probs):
        if p < threshold and any(combo):
            candidates.append((_effort(*combo), p, dict(zip(ACTIONS, combo))))
    if not candidates:
        return None
    effort, p, actions = min(candidates, key=lambda t: (t[0], t[1]))
    return {"actions": actions, "new_probability": float(p), "steps": action_text(actions, base)}


def action_text(actions: dict, raw: pd.Series) -> list[str]:
    steps = []
    if actions.get("on_time_months"):
        steps.append(f"Pay at least the minimum on time for the next {actions['on_time_months']} months, then apply again")
    if actions["bring_current"]:
        steps.append("Clear the overdue amount so your account is up to date")
    if actions["cut_balance"]:
        target = raw["BILL_AMT1"] * (1 - actions["cut_balance"])
        steps.append(f"Bring your balance down by {actions['cut_balance']:.0%} (to about NT${target:,.0f})")
    if actions["pay_more"]:
        amt = actions["pay_more"] * max(raw["BILL_AMT2"], 0)
        steps.append(f"Pay at least {actions['pay_more']:.0%} of your monthly bill (about NT${amt:,.0f})")
    return steps
