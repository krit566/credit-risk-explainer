# Data card: Default of Credit Card Clients

| | |
|---|---|
| **Source** | UCI Machine Learning Repository, dataset 350 ([link](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients)). Yeh, I-C. and Lien, C-H. (2009), *Expert Systems with Applications* |
| **Licence** | CC BY 4.0, as listed on the UCI page (reuse allowed with credit) |
| **Who is in it** | 30,000 credit card holders of one bank in Taiwan, April to September 2005 |
| **Target** | `default` = 1 if the customer defaulted in the following month (about 22% did) |
| **Features** | Credit limit, 6 months of repayment status, bill amounts and payment amounts |
| **Sensitive columns** | `SEX`, `EDUCATION`, `MARRIAGE`, `AGE`: kept to audit fairness, not used as model features |
| **Consent and privacy** | Published anonymised by the original researchers; no names or IDs. Raw data is not committed to this repo (`data/` is in .gitignore); `notebooks/01_data.ipynb` downloads it. `web/public/sample_scores.csv` is committed: 7,500 test customers with only the outcome, the model's score and reasons, sex, age band and education |
| **Known issues** | `EDUCATION` has undocumented codes 0, 5 and 6; `MARRIAGE` has 0. Amounts are in New Taiwan dollars |
| **Not suitable for** | Real lending decisions. It is 2005 data from one bank in one country, so patterns may not hold elsewhere or today |
