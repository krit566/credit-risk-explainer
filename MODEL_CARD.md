# Model card: credit default model

**What it does.** Estimates the probability that a credit card customer defaults next month, from 6 months of repayment status, bills and payments.

**Model.** LightGBM gradient boosting, 25 features, monotonic constraints on lateness (risk can only go up) and on share of bill paid (risk can only go down). Baseline: logistic regression.

**Data.** UCI Default of Credit Card Clients (Taiwan, 2005), 30,000 customers, 22% defaulted. 75/25 stratified split, seed 42. See `DATA_CARD.md`.

**Performance (7,500 test customers).**

| Model | ROC-AUC | PR-AUC | KS | Brier |
|---|---|---|---|---|
| Logistic regression | 0.748 | 0.498 | 0.393 | 0.143 |
| LightGBM (constrained) | 0.779 | 0.558 | 0.427 | 0.135 |

**Decision threshold.** 0.18, chosen on out-of-fold training predictions to minimise expected cost with a missed defaulter costing 5x a wrongly declined good customer.

**Not used as features.** Sex, age, education, marital status. Used only for the audit.

**Known issues.** Under-25s are approved less often (disparate impact 0.74) and age can be predicted from the features with AUC 0.78, mainly through credit limit. See `ETHICS.md`.

**Intended use.** Teaching and portfolio. **Not** for real lending decisions.
