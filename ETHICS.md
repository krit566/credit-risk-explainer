# Ethics checklist

Every item below is checked in code, not just promised. Run `notebooks/08_ethics.ipynb` (or open **Level 6 · Ethics council** in the dashboard) to see the live result. Numbers are from the 7,500-customer test set.

India context: the RBI's FREE-AI framework (Aug 2025) asks lenders to test AI for bias and make credit decisions explainable; the DPDP Rules 2025 add consent and notice duties for personal data.

| # | Question | How it is checked | Result | Code |
|---|---|---|---|---|
| 1 | May we use this data? | Licence and source recorded | CC BY 4.0, anonymised, no IDs; raw data not committed | `DATA_CARD.md`, `.gitignore` |
| 2 | Could anyone be re-identified? | k-anonymity on sex + education + marriage + age, k = 5 | Exact age: 2.4% of people sit in groups under 5. Age bands: 0.1%. So reports and the app only ever show age **bands** | `ethics.k_anonymity` |
| 3 | Does the model use sensitive attributes? | Test that `FEATURES` and `SENSITIVE` never overlap | Never used as features | `tests/test_pipeline.py` |
| 4 | Do they leak in through proxies? | Train a small model to predict each attribute from the model's features | **Age: AUC 0.78 (strong proxy, via credit limit).** Education 0.68, sex 0.57, marriage 0.55 | `ethics.proxy_check` |
| 5 | Are groups treated equally? | Four-fifths rule (approval ratio ≥ 0.8) and equalized-odds difference ≤ 0.1 | Sex and marriage pass. Age fails (0.74, 0.17); education borderline (0.82, 0.11). Reported, explained, mitigation shown | `fairness.py`, `ethics.equalized_odds_difference` |
| 6 | Can it be fixed, at what cost? | Per-group thresholds what-if | Age gap closes (0.74 → 0.95) and expected cost even drops slightly (0.565 → 0.554); not shipped because using age at decision time is illegal in many places. Policy decision | `fairness.group_thresholds` |
| 7 | Can the model learn something indefensible? | LightGBM monotonic constraints: more lateness never lowers risk, paying more never raises it | 0% violations. Without constraints, 28% of customers got a *lower* risk when their September delay went up by a month | `models.MONOTONE`, `ethics.monotonic_check` |
| 8 | Is every decline explained? | SHAP top-3 reasons + a counterfactual fix for every decline | Fix found for ~3 in 4 declines; the rest get reasons only | `explain.py` |
| 9 | Can the LLM leak or invent? | LLM gets reasons and steps only (no personal fields); guardrail rejects invented numbers or protected words; template fallback | Tested on good and bad letters | `letters.py`, `ethics.letter_inputs_are_clean` |
| 10 | Can a person challenge it? | Every letter offers review by a person within 30 days | In every letter | `letters.py` |
| 11 | Is the synthetic data labelled? | Thin-file results say "synthetic" everywhere they appear | README, notebook 07, app | `thin_file.py` |

## Limits
2005 data from one bank in Taiwan. Not for real lending decisions. A real deployment would also need drift monitoring, a periodic re-audit, and consent records for any UPI data (Account Aggregator framework).
