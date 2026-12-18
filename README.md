# credit-risk-explainer

Credit default model that explains every decline in English or Hindi, with fairness checks and an early-warning watchlist.

Built on the [UCI Default of Credit Card Clients](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients) data (30,000 card holders, Taiwan, 2005). See [DATA_CARD.md](DATA_CARD.md).

## What it does

| Part | Result on the 7,500-customer test set | Where |
|---|---|---|
| Default model | LightGBM **ROC-AUC 0.780** vs logistic regression 0.748; threshold 0.18 chosen from a 5:1 cost ratio, cuts expected cost 24% vs a 0.5 cut-off | `notebooks/03_models.ipynb` |
| Fairness audit | Sex and marital status balanced (disparate impact 0.95+). **Under-25s approved less** (disparate impact 0.73), partly through credit limit acting as a proxy for age | `notebooks/04_fairness.ipynb` |
| "Why was I declined?" letters | SHAP reasons + a counterfactual fix (found for 155 of 200 declined applicants), written in **English or Hindi** by Claude, checked by a guardrail, with a template fallback | `notebooks/05_decline_letters.ipynb` |
| Early-warning watchlist | Using only April-June, flags October defaulters about 4 months ahead: **lift 2.6** in the riskiest 10% | `notebooks/06_early_warning.ipynb` |
| Thin-file scoring | On **synthetic** UPI-style data, scores people with no credit history: at a 10% risk tolerance, approves ~60% of applicants a bank would reject today | `notebooks/07_thin_file.ipynb` |
| What-if dashboard | Change an applicant's numbers and see the decision, reasons and letter; move the threshold and see fairness gaps move | `app/streamlit_app.py` |

Sensitive columns (`SEX`, `AGE`, `EDUCATION`, `MARRIAGE`) are **never model features**. They are joined back only to audit outcomes.

## Run it (Windows, PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt          # also installs src/ as the credit_risk package

# 1. download the data (writes data/credit.csv)
jupyter nbconvert --to notebook --execute --inplace notebooks/01_data.ipynb

# 2. train the models (writes models/*.joblib)
python -m credit_risk.train

# 3. open the dashboard
streamlit run app/streamlit_app.py

# tests
pytest
```

On macOS/Linux, activate with `source .venv/bin/activate`.

The letters use Claude when an API key is available (`$env:ANTHROPIC_API_KEY="..."` in PowerShell, or `ant auth login`); without one, the template letter is used and everything else works the same. Set `CRX_LLM_MODEL` to change the model (default `claude-opus-5-5`).

## How it is organised

```
src/credit_risk/
  data.py           load, clean, engineered features, train/test split
  models.py         logistic regression + LightGBM, metrics (AUC, KS, Brier), cost-based threshold
  fairness.py       per-group approval, false decline rate, AUC; disparate impact; per-group threshold what-if
  explain.py        SHAP reasons, counterfactual search over actions the customer controls
  letters.py        facts -> Claude letter (EN/HI) -> guardrail check -> template fallback
  early_warning.py  April-June features + trends, watchlist metrics
  thin_file.py      synthetic UPI-style data generator, approvals at a risk budget
  train.py          trains and saves the models the dashboard uses
notebooks/01-07     one notebook per step, each ends with its takeaways
app/                Streamlit dashboard
tests/              pytest on a small fake dataset (no download needed)
```

## Design choices worth knowing

- **ROC-AUC, not accuracy.** 78% of customers pay, so "approve everyone" is 78% accurate and useless.
- **Threshold from costs.** A missed defaulter is assumed to cost 5x a wrongly declined good customer, which puts the cut-off near 1/(1+5) ≈ 0.17, not 0.5. It is picked on cross-validated training predictions, never on the test set.
- **The LLM only words the letter.** The model decides, SHAP and the counterfactual choose the content, and `check_letter` rejects any letter that invents a number or mentions a protected attribute.
- **Counterfactuals only use actions a customer can take**: paying on time for the next months, clearing the overdue amount, cutting the balance, paying more of the bill. Age, sex, education, marital status and credit limit are never changed.
- **Thin-file data is synthetic** and labelled as such: it shows the method, not real-world accuracy.

## Limitations

2005 data from one bank in one country; not for real lending decisions. Fairness gaps by age are reported, not fixed: per-group thresholds close them in the what-if, but using a protected attribute at decision time is illegal in many places, so the right fix is a policy decision.

## Licence

Code: MIT (see LICENSE). Data: CC BY 4.0, Yeh and Lien (2009).
