import numpy as np
import pandas as pd

from credit_risk import early_warning as ew
from credit_risk import explain, fairness, letters, models, thin_file
from credit_risk.data import FEATURES, SENSITIVE, TARGET, readable_groups, split


def test_clean_fixes_codes(credit):
    assert set(credit["EDUCATION"]) <= {1, 2, 3, 4}
    assert set(credit["MARRIAGE"]) <= {1, 2, 3}
    assert credit["PAY_RATIO_1"].between(0, 1).all()


def test_model_never_sees_sensitive_columns():
    assert not set(SENSITIVE) & set(FEATURES)


def test_models_beat_chance(credit):
    train, test = split(credit)
    for make in (models.make_logreg, models.make_gbm):
        m = models.fit(make(), train)
        assert models.evaluate(test[TARGET], models.predict_proba(m, test))["ROC-AUC"] > 0.7


def test_best_threshold_matches_theory():
    # with perfectly calibrated scores, cost 5:1 gives a cut-off near 1/(1+5)
    rng = np.random.default_rng(1)
    p = rng.random(200000)
    y = (rng.random(200000) < p).astype(int)
    assert abs(models.best_threshold(y, p) - 1 / 6) < 0.03


def test_fairness_report_math():
    y = np.array([0, 0, 1, 1, 0, 0, 1, 1])
    p = np.array([.1, .9, .9, .1, .1, .1, .9, .9])
    g = pd.Series(list("AAAABBBB"))
    r = fairness.group_report(y, p, g, threshold=0.5)
    assert r.loc["A", "approval_rate"] == 0.5 and r.loc["B", "approval_rate"] == 0.5
    assert r.loc["A", "fpr"] == 0.5 and r.loc["B", "fpr"] == 0.0
    s = fairness.summary(r)
    assert s["disparate_impact"] == 1.0 and s["equal_opportunity_gap"] == 0.5


def test_counterfactual_flips_decision(credit):
    train, test = split(credit)
    gbm = models.fit(models.make_gbm(), train)
    p = models.predict_proba(gbm, test)
    thr = 0.5
    declined = test[(p >= thr) & (p < 0.7)]
    found = 0
    for _, row in declined.head(20).iterrows():
        cf = explain.counterfactual(gbm, row, thr)
        if cf:
            found += 1
            assert cf["new_probability"] < thr and cf["steps"]
    assert found > 0


def test_template_letters_pass_guardrail(credit):
    row = credit.iloc[0]
    reasons = [{"feature": "PAY_0", "value": 2.0, "impact": 0.5, "text": explain.describe("PAY_0", 2)},
               {"feature": "UTIL_1", "value": 0.93, "impact": 0.3, "text": explain.describe("UTIL_1", 0.93)}]
    cf = {"actions": {"on_time_months": 3, "bring_current": 1, "cut_balance": 0.25, "pay_more": 0}, "new_probability": 0.2,
          "steps": explain.action_text({"on_time_months": 3, "bring_current": 1, "cut_balance": 0.25, "pay_more": 0}, row)}
    for lang in ("en", "hi"):
        facts = letters.build_facts(reasons, cf, row, lang)
        out = letters.write_letter(facts, use_llm=False)
        assert out["source"] == "template" and out["problems"] == [], out


def test_guardrail_catches_bad_letter():
    facts = {"lang": "en", "reasons": ["Your September payment was 2 months late"], "steps": []}
    bad = "Dear Applicant, because you are female and your balance is NT$99,999 we decline."
    problems = letters.check_letter(bad, facts)
    assert any("female" in p for p in problems) and any("99999" in p for p in problems)


def test_early_warning_features_ignore_recent_months(credit):
    assert not {"PAY_0", "PAY_2", "PAY_3", "BILL_AMT1", "PAY_AMT1"} & set(ew.EW_FEATURES)
    d = ew.add_trend_features(credit)
    m = ew.watchlist_metrics(d[TARGET], d["EW_MONTHS_LATE"], 0.1)
    assert 0 <= m["precision"] <= 1


def test_thin_file_generator_and_budget():
    df = thin_file.generate(5000)
    assert set(thin_file.THIN_FEATURES) <= set(df.columns)
    assert 0.08 < df["default"].mean() < 0.35
    r = thin_file.approvals_at_risk_budget(df["default"], -df["bill_on_time_rate"], 0.10)
    assert r["default_rate_of_approved"] <= 0.10


def test_readable_groups(credit):
    g = readable_groups(credit)
    assert set(g["SEX"]) <= {"Male", "Female"}


def test_ethics_checks(credit):
    from credit_risk import ethics
    k = ethics.k_anonymity(credit)
    assert 0 <= k["share_at_risk"] <= 1 and k["smallest_group"] >= 1
    assert ethics.k_anonymity(credit, band_age=True)["share_at_risk"] <= k["share_at_risk"]
    train, test = split(credit)
    gbm = models.fit(models.make_gbm(), train)
    assert ethics.monotonic_check(gbm, test, "PAY_0", 1, n=200) == 0.0      # constraint holds
    p = models.predict_proba(gbm, test)
    eod = ethics.equalized_odds_difference(test[TARGET], p, readable_groups(test)["SEX"], 0.5)
    assert 0 <= eod <= 1
    assert ethics.letter_inputs_are_clean({"lang": "en", "reasons": ["x"], "steps": []})
    assert not ethics.letter_inputs_are_clean({"lang": "en", "reasons": [], "steps": [], "AGE": 30})


def test_self_check_row_without_sensitive_columns():
    from credit_risk.data import clean as clean_
    row = {"LIMIT_BAL": 100000, **{c: 0 for c in ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]},
           **{f"BILL_AMT{i}": 50000 for i in range(1, 7)}, **{f"PAY_AMT{i}": 5000 for i in range(1, 7)}}
    out = clean_(pd.DataFrame([row]))
    assert set(FEATURES) <= set(out.columns)


def test_download_gives_the_same_columns_and_rejects_a_wrong_file(tmp_path, credit):
    import pytest

    from credit_risk.data import PAY_STATUS, RAW_FEATURES, TARGET as T, download, load_raw
    rows = 30000
    raw = pd.DataFrame({"ID": range(rows), **{f"X{i}": i for i in range(1, 24)}, "Y": 0})
    raw.to_csv(tmp_path / "uci.csv", index=False)
    download(tmp_path / "credit.csv", tmp_path / "uci.csv")
    out = load_raw(tmp_path / "credit.csv").iloc[0]
    # X1 limit, X2-X5 sex, education, marriage, age, X6-X11 status, X12-X17 bills, X18-X23 payments
    assert [out["LIMIT_BAL"], out["SEX"], out["AGE"], out[PAY_STATUS[0]], out["BILL_AMT1"], out["PAY_AMT6"]] == [1, 2, 5, 6, 12, 23]
    assert set(out.index) == set(RAW_FEATURES + SENSITIVE + [T])
    raw.head(10).to_csv(tmp_path / "uci.csv", index=False)
    with pytest.raises(ValueError):
        download(tmp_path / "bad.csv", tmp_path / "uci.csv")
    assert not (tmp_path / "bad.csv").exists()
