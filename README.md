# credit-risk-explainer

Credit default model that explains every decline in English or Hindi, with fairness checks and an early-warning watchlist.

Built on the [UCI Default of Credit Card Clients](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients) data (30,000 card holders, Taiwan, 2005). See [DATA_CARD.md](DATA_CARD.md).

## What it does

| Part | Result on the 7,500-customer test set | Where |
|---|---|---|
| Default model | LightGBM **ROC-AUC 0.779** vs logistic regression 0.748, with monotonic constraints (more lateness never lowers risk); threshold 0.18 from a 5:1 cost ratio cuts expected cost 23% vs a 0.5 cut-off | `notebooks/03_models.ipynb` |
| Fairness audit | Sex and marital status balanced (disparate impact 0.95+). **Under-25s approved less** (disparate impact 0.74); a proxy test shows age can be predicted from the features with AUC 0.78, mainly through credit limit | `notebooks/04_fairness.ipynb` |
| "Why was I declined?" letters | SHAP reasons + a counterfactual fix (found for 155 of 200 declined applicants), written in **English or Hindi** by Claude, checked by a guardrail, with a template fallback | `notebooks/05_decline_letters.ipynb` |
| Early-warning watchlist | Using only April-June, flags October defaulters about 4 months ahead: **lift 2.6** in the riskiest 10% | `notebooks/06_early_warning.ipynb` |
| Thin-file scoring | On **synthetic** UPI-style data, scores people with no credit history: at a 10% risk tolerance, approves ~60% of applicants a bank would reject today | `notebooks/07_thin_file.ipynb` |
| Ethics checks | k-anonymity, proxy test, four-fifths and equalized-odds flags, monotonic-constraint test, LLM input and guardrail tests; 10 of 12 checks pass, 2 flagged and explained | `ETHICS.md`, `notebooks/08_ethics.ipynb` |
| **Separate vault per organization** | Each lender's data and model are encrypted with that lender's own key; four break-in attempts are tested and blocked | `SECURITY.md`, `src/credit_risk/vault.py` |
| **Lender model report** (web) | Drop in a CSV of past customers with a risk score and see accuracy, fairness and decline reasons, with a cut-off you can drag and Penny as a guide. The file never leaves the browser | `web/` |
| **Credit Quest** game dashboard | Seven one-minute games played by tapping, with up to three stars each. **Penny**, an animated piggy bank, explains each level first, gives hints while you play and says what it taught. The charts and numbers behind each game sit in a closed box at the bottom of the level | `app/streamlit_app.py` |

Sensitive columns (`SEX`, `AGE`, `EDUCATION`, `MARRIAGE`) are **never model features**. They are joined back only to audit outcomes.

## Credit Quest: one app, four panels

| Panel | What you do | Behind it |
|---|---|---|
| 🏦 Bank | Lock customer files away, then try the right key and another bank's key | A separate encrypted vault for each bank |
| 🎮 Customer | Play the seven games below | The whole project, one level at a time |
| 🔗 Connect | Join one customer to their bank; the customer says yes or no | `src/credit_risk/connect.py`: a yes that ends after 90 days and can be taken back |
| 📊 Dashboard | See that customer as the customer, then as the bank | Toy score, reasons, best next step, and who looked |

The banks and customers in these panels are made up, and each visitor's copy is deleted when the visit ends, unless they save it.

**Saving (optional).** Give the app the address of any Postgres database, such as a free [Neon](https://neon.com) one, as the
`DATABASE_URL` secret (on Streamlit: app settings, then Secrets) or environment variable. A "Save" box then appears. Each save
gets a random code that opens it on any device. How it is protected: [SECURITY.md](SECURITY.md).

### Separate sign-ins

With a database, the home page also has a **Sign in** button for real accounts, one door for banks and one for customers:

1. A bank makes an account, adds a made-up customer and gets a one-time invite code.
2. The customer uses the code to make their own account. They see only their own dashboard.
3. The bank sees that dashboard only after the customer says yes, for 90 days or until the customer stops it.

The yes is a real key, not only a setting: until the customer says yes, the bank has no key that opens the file, even with a
copy of the whole database. Details and limits: [SECURITY.md](SECURITY.md), code: `src/credit_risk/accounts.py`.

![Dashboard for a connected customer](docs/images/credit_quest_dashboard.png)

### The seven games

![Credit Quest start screen](docs/images/credit_quest_start.png)

| Level | What you do | Behind it |
|---|---|---|
| 1 · 📝 Your score | Four taps give a 300-900 toy score; guess which power-up lifts it most | Default model, SHAP, decline letter |
| 2 · 🔍 Flip the no | Pick the two moves that turn a real decline into a yes | Counterfactual actions |
| 3 · ⚖️ Be fair | Find the good payers who heard no, then pick the fair fix | Four-fifths rule, per-group cut-offs |
| 4 · 📡 Beat the computer | Five rounds against the model: which customer stops paying? | Early-warning model and watchlist |
| 5 · 🌱 First loan | Get a yes with the fewest good habits (synthetic data) | Thin-file scoring |
| 6 · 🛡️ OK or not OK? | Judge six things a bank's computer might do | Twelve live ethics checks |
| 7 · 🔐 Hack the bank | Try four break-ins on another lender's data | Encrypted vaults, own models, audit log |

![Level 1 self-check](docs/images/credit_quest_selfcheck.png)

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

### Hosting the game

**Live: https://credit-quest-krit566.streamlit.app**

It runs on [Streamlit Community Cloud](https://share.streamlit.io) from this repo: main file `app/streamlit_app.py`.
`app/requirements.txt` lists only what the game needs. On its first start it downloads the data from UCI and trains its models,
which took about 20 seconds on a laptop. The hosted copy has no Claude option, so letters use the template.

## The lender model report

**Live: https://lender-model-report.vercel.app**

A React screen for checking any credit model, not only the one in this project. It needs [Node.js](https://nodejs.org) 22 or newer.

```powershell
cd web
npm install
npm run dev
```

The file needs a column with what happened (1 did not pay, 0 paid) and one with the predicted risk (0 to 1). Columns for groups
and decline reasons are optional. All of the calculation happens in the browser, so there is no server that could leak a
lender's data. `src/credit_risk/report.py` does the same calculation in Python, and both sides are tested against one shared
expected report. To host it, point Vercel at this repo with **Root Directory** set to `web`.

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
  ethics.py         k-anonymity, proxy check, equalized odds, monotonic check
  vault.py          one encrypted vault per organization, access keys, sealed audit log
  vault_demo.py     three made-up lenders, their own models, and the break-in attempts
  report.py         the lender report calculation (reference version for web/src/engine.ts)
  sample_scores.py  makes the sample file for the web screen
  train.py          trains and saves the models the dashboard uses
notebooks/01-08     one notebook per step, each ends with its takeaways
app/                Credit Quest dashboard (streamlit_app.py = levels, ui.py = mauve theme, stars and ranks)
.streamlit/         theme colours
scripts/            make_mascot.py draws Penny (web/public/penny, used by both sites), gpu_benchmark.py compares CPU and GPU training
web/                the lender model report (React, TypeScript, Vite)
SECURITY.md         what the vaults protect against, and what they do not yet
ETHICS.md           the ethics checklist with results
MODEL_CARD.md       what the model is for and where it fails
tests/              pytest on a small fake dataset (no download needed)
```

## Design choices worth knowing

- **ROC-AUC, not accuracy.** 78% of customers pay, so "approve everyone" is 78% accurate and useless.
- **Threshold from costs.** A missed defaulter is assumed to cost 5x a wrongly declined good customer, which puts the cut-off near 1/(1+5) ≈ 0.17, not 0.5. It is picked on cross-validated training predictions, never on the test set.
- **The LLM only words the letter.** The model decides, SHAP and the counterfactual choose the content, and `check_letter` rejects any letter that invents a number or mentions a protected attribute.
- **Counterfactuals only use actions a customer can take**: paying on time for the next months, clearing the overdue amount, cutting the balance, paying more of the bill. Age, sex, education, marital status and credit limit are never changed.
- **Thin-file data is synthetic** and labelled as such: it shows the method, not real-world accuracy.

## Does a GPU help?

Measured on an RTX 3050 laptop GPU with `scripts/gpu_benchmark.py` (XGBoost, 400 trees):

| Training rows | CPU | GPU | GPU speed-up |
|---|---|---|---|
| 22,500 (the real training set) | 0.56 s | 0.56 s | none |
| 200,000 | 3.43 s | 1.36 s | 2.5x |
| 1,000,000 | 17.01 s | 6.15 s | 2.8x |

The larger sets repeat the real rows with a little noise, so they show speed only. Accuracy is about the same either way
(ROC-AUC 0.780 on CPU, 0.779 on GPU, 0.779 for the LightGBM model in use). To run it: `pip install -r requirements-gpu.txt`.

## Limitations

2005 data from one bank in one country; not for real lending decisions. Fairness gaps by age are reported, not fixed: per-group thresholds close them in the what-if, but using a protected attribute at decision time is illegal in many places, so the right fix is a policy decision.

## Licence

Code: MIT (see LICENSE). Data: CC BY 4.0, Yeh and Lien (2009).
