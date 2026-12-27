"""The report calculation, checked against slower code and against the expected report shared with the web screen.

After a deliberate change to report.py, refresh the shared files with:  python tests/test_report.py
"""
import json

import numpy as np
import pandas as pd
import pytest

from credit_risk import fairness, models, report
from credit_risk.data import ROOT

FIXTURES = ROOT / "web" / "src" / "fixtures"
COLS = ("defaulted", "risk_score", ["sex", "age"], ["reason_1", "reason_2"])


def scored(n=2000, seed=0):
    rng = np.random.default_rng(seed)
    p = rng.beta(2, 6, n).round(2)               # two decimals, so many scores sit exactly on a cut-off
    return pd.DataFrame({
        "defaulted": (rng.random(n) < p).astype(int), "risk_score": p,
        "sex": rng.choice(["F", "M", "X"], n, p=[.5, .45, .05]), "age": rng.integers(18, 80, n),
        "reason_1": rng.choice(["Late", "High use"], n), "reason_2": rng.choice(["Late", ""], n)})


def as_csv(df) -> bytes:
    return df.to_csv(index=False, lineterminator="\n").encode()


def make(data: bytes) -> dict:
    return report.build(report.read_upload(data, *COLS), *COLS)


def test_shared_expected_report_is_current():
    expected = json.loads((FIXTURES / "expected.json").read_text())
    assert json.loads(json.dumps(make((FIXTURES / "scored.csv").read_bytes()))) == expected


def test_report_matches_the_slow_calculation():
    df = scored()
    r = make(as_csv(df))
    y, p = df["defaulted"], df["risk_score"]
    assert r["metrics"]["auc"] == pytest.approx(models.evaluate(y, p)["ROC-AUC"])
    sex = {g["name"]: g for g in r["groups"][0]["groups"]}
    assert set(sex["X"]) == {"name", "n"}                       # too small to show rates
    for i in (9, 19, 49):
        cut = r["cutoffs"][i]
        assert r["declined"][i] == (p >= cut).sum()
        assert r["wrongly_declined"][i] == ((p >= cut) & (y == 0)).sum()
        assert r["missed_defaulters"][i] == ((p < cut) & (y == 1)).sum()
        slow = fairness.group_report(y, p, df["sex"], cut)
        for g in ("F", "M"):
            assert sex[g]["approval_rate"][i] == pytest.approx(slow.loc[g, "approval_rate"], abs=1e-4)
            assert sex[g]["wrongly_declined_rate"][i] == pytest.approx(slow.loc[g, "fpr"], abs=1e-4)
        late = next(x for x in r["reasons"] if x["reason"] == "Late")
        assert late["declined"][i] == ((p >= cut) & ((df.reason_1 == "Late") | (df.reason_2 == "Late"))).sum()
    assert sum(r["histogram"]["paid"]) + sum(r["histogram"]["defaulted"]) == len(df)


@pytest.mark.parametrize("change, words", [
    (lambda d: d.head(100), "between 500"),
    (lambda d: d.assign(risk_score=18), "between 0 and 1"),
    (lambda d: d.assign(risk_score=d.risk_score.where(d.index != 5)), "between 0 and 1"),
    (lambda d: d.assign(defaulted=2), "must be 1"),
    (lambda d: d.assign(defaulted=0), "at least 30"),
    (lambda d: d.drop(columns="sex"), "no column called: sex"),
    (lambda d: d.assign(sex=[f"id{i}" for i in d.index]), "different values"),
    (lambda d: d.assign(reason_1=[f"free text {i}" for i in d.index]), "different reasons"),
])
def test_bad_files_get_a_clear_answer(change, words):
    with pytest.raises(report.BadUpload, match=words):
        make(as_csv(change(scored())))


if __name__ == "__main__":
    FIXTURES.mkdir(exist_ok=True)
    data = as_csv(scored())
    (FIXTURES / "scored.csv").write_bytes(data)
    (FIXTURES / "expected.json").write_text(json.dumps(make(data)) + "\n")
