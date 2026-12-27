"""Make the sample file for the web screen from this project's own model and test customers.

Run from the repo root:  python -m credit_risk.sample_scores
"""
import numpy as np
import pandas as pd

from . import explain, models
from .data import FEATURES, ROOT, SEED, TARGET, load_clean, readable_groups, split

SAMPLE_PATH = ROOT / "web" / "public" / "sample_scores.csv"

REASON_OF = {
    "PAY_0": "Late on the latest payment",
    **{c: "Late payments in earlier months" for c in ["PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6", "MONTHS_LATE"]},
    "MAX_DELAY": "A long payment delay",
    "LIMIT_BAL": "Low credit limit",
    "UTIL_1": "High use of the credit limit", "UTIL_AVG": "High use of the credit limit",
    "PAY_RATIO_1": "Small share of the bill paid", "PAY_RATIO_AVG": "Small share of the bill paid",
    **{f"BILL_AMT{i}": "Bill size" for i in range(1, 7)},
    **{f"PAY_AMT{i}": "Small payment amounts" for i in range(1, 7)},
}


def make_sample() -> pd.DataFrame:
    train, test = split(load_clean())
    gbm = models.fit(models.make_gbm(), train)
    sv = explain.shap_values(explain.make_explainer(gbm), test)
    rows = []
    for values in sv:
        found = []
        for i in np.argsort(-values):
            if values[i] <= 0 or len(found) == 3:
                break
            reason = REASON_OF[FEATURES[i]]
            if reason not in found:
                found.append(reason)
        rows.append(found + [""] * (3 - len(found)))
    groups = readable_groups(test)
    out = pd.DataFrame({"defaulted": test[TARGET], "risk_score": models.predict_proba(gbm, test).round(4),
                        "sex": groups["SEX"], "age_band": groups["AGE"], "education": groups["EDUCATION"]})
    out[["reason_1", "reason_2", "reason_3"]] = rows
    return out.sample(frac=1, random_state=SEED)


if __name__ == "__main__":
    make_sample().to_csv(SAMPLE_PATH, index=False, lineterminator="\n")
    print("Saved", SAMPLE_PATH)
