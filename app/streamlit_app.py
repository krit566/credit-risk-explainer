"""Credit risk explainer dashboard.

Run from the repo root:  streamlit run app/streamlit_app.py
Tab 1: pick an applicant, change their numbers, watch the decision, reasons and letter update.
Tab 2: move the decision threshold and watch the fairness numbers move with it.
"""
import numpy as np
import pandas as pd
import streamlit as st

from credit_risk import explain, fairness, letters, models
from credit_risk.data import DATA_PATH, FEATURES, SENSITIVE, TARGET, clean, load_clean, readable_groups, split

st.set_page_config(page_title="Credit risk explainer", layout="wide")


@st.cache_resource
def load_everything():
    df = load_clean()
    _, test = split(df)
    try:
        bundle = models.load("gbm")
    except FileNotFoundError:
        from credit_risk import train
        train.main()
        bundle = models.load("gbm")
    gbm = bundle["model"]
    p = models.predict_proba(gbm, test)
    return test, gbm, bundle["threshold"], p, explain.make_explainer(gbm), readable_groups(test)


if not DATA_PATH.exists():
    st.error("data/credit.csv is missing. Run notebooks/01_data.ipynb first.")
    st.stop()

test, gbm, default_threshold, p_test, explainer, groups = load_everything()

st.title("Credit risk explainer")
st.caption("Default model on the UCI Taiwan credit card data (2005). A teaching project, not for real lending decisions.")
tab_app, tab_fair, tab_card = st.tabs(["Applicant what-if", "Fairness what-if", "Model card"])

# ---------------- Tab 1: one applicant ----------------
with tab_app:
    left, right = st.columns([1, 2])
    with left:
        st.subheader("Pick an applicant")
        which = st.radio("Start from", ["A declined applicant", "An approved applicant"], horizontal=True)
        pool = np.where(p_test >= default_threshold)[0] if which.startswith("A declined") else np.where(p_test < default_threshold)[0]
        pick = st.number_input(f"Applicant number (0 to {len(pool) - 1})", 0, len(pool) - 1, 3)
        base = test.iloc[pool[pick]].copy()

        st.subheader("Change their numbers")
        status_help = "-2 no spending, -1 paid in full, 0 paid minimum, 1-8 months late"
        row = base.copy()
        row["PAY_0"] = st.slider("September status", -2, 8, int(base["PAY_0"]), help=status_help)
        row["PAY_2"] = st.slider("August status", -2, 8, int(base["PAY_2"]), help=status_help)
        row["PAY_3"] = st.slider("July status", -2, 8, int(base["PAY_3"]), help=status_help)
        row["LIMIT_BAL"] = st.number_input("Credit limit (NT$)", 10000, 1000000, int(base["LIMIT_BAL"]), step=10000)
        row["BILL_AMT1"] = st.number_input("September bill (NT$)", -50000, 1000000, int(base["BILL_AMT1"]), step=1000)
        row["PAY_AMT1"] = st.number_input("September payment (NT$)", 0, 1000000, int(base["PAY_AMT1"]), step=1000)
        threshold = st.slider("Decision threshold", 0.05, 0.60, float(default_threshold), 0.01,
                              help="Decline when predicted default probability is at or above this")

    row = clean(pd.DataFrame([row])).iloc[0]          # recompute utilisation, pay ratio, ...
    prob = float(gbm.predict_proba(pd.DataFrame([row[FEATURES]]))[:, 1][0])
    declined = prob >= threshold

    with right:
        c1, c2, c3 = st.columns(3)
        c1.metric("Predicted default probability", f"{prob:.1%}")
        c2.metric("Decision", "DECLINE" if declined else "APPROVE")
        c3.metric("Actually defaulted (data)", "Yes" if base[TARGET] == 1 else "No")

        sv = explain.shap_values(explainer, pd.DataFrame([row]))[0]
        st.subheader("What pushed the score")
        contrib = pd.Series(sv, index=FEATURES)
        top = contrib.reindex(contrib.abs().sort_values(ascending=False).index[:8])
        st.caption("SHAP values in log-odds. Positive bars push towards default, negative towards approval.")
        st.bar_chart(top.rename("SHAP"), horizontal=True)

        if declined:
            reasons = explain.top_reasons(row, sv, k=3)
            cf = explain.counterfactual(gbm, row, threshold)
            st.subheader("Reasons")
            for r in reasons:
                st.write("•", r["text"])
            st.subheader("What would change the decision")
            if cf:
                for s in cf["steps"]:
                    st.write("•", s)
                st.caption(f"Probability after these steps: {cf['new_probability']:.1%}")
            else:
                st.write("No small change is enough for this applicant.")

            st.subheader("Decline letter")
            lang = st.radio("Language", ["English", "हिन्दी (Hindi)"], horizontal=True)
            use_llm = st.toggle("Write with Claude (needs ANTHROPIC_API_KEY)", value=False)
            facts = letters.build_facts(reasons, cf, row, "hi" if lang.startswith("हिन्दी") else "en")
            out = letters.write_letter(facts, use_llm=use_llm)
            st.text_area("Letter", out["letter"], height=380)
            note = f" ({out['note']})" if out.get("note") else ""
            check = "passed" if not out["problems"] else f"problems: {out['problems']}"
            st.caption(f"Written by: {out['source']}{note}. Guardrail check: {check}.")
        else:
            st.success("Approved. Try raising the September status or the bill to see when it flips.")

# ---------------- Tab 2: fairness ----------------
with tab_fair:
    st.subheader("Move the threshold, watch the groups")
    col = st.selectbox("Sensitive attribute (never a model feature)", SENSITIVE, index=3)
    thr = st.slider("Decision threshold ", 0.05, 0.60, float(default_threshold), 0.01)
    report = fairness.group_report(test[TARGET], p_test, groups[col], thr)
    s = fairness.summary(report)
    m1, m2, m3 = st.columns(3)
    m1.metric("Disparate impact (≥ 0.8 is the rule of thumb)", f"{s['disparate_impact']:.2f}")
    m2.metric("Gap in good payers wrongly declined", f"{s['equal_opportunity_gap'] * 100:.1f} pts")
    m3.metric("Expected cost per applicant", f"{models.expected_cost(test[TARGET], p_test, thr):.3f}")
    for w in fairness.flag(s):
        st.warning(w)
    st.bar_chart(report[["approval_rate", "fpr"]].rename(columns={"approval_rate": "Approved", "fpr": "Good payers declined"}))
    st.dataframe(report.style.format({c: "{:.1%}" for c in ["default_rate", "approval_rate", "tpr", "fpr"]}
                                     | {"auc": "{:.3f}", "mean_score": "{:.3f}"}))
    st.caption("Groups under 200 people are shown but left out of the headline gaps.")

    st.subheader("Trade-off across thresholds")
    grid = np.round(np.arange(0.08, 0.5, 0.02), 2)
    curve = pd.DataFrame([{"threshold": t,
                           "disparate impact": fairness.summary(fairness.group_report(test[TARGET], p_test, groups[col], t))["disparate_impact"],
                           "cost": models.expected_cost(test[TARGET], p_test, t)} for t in grid]).set_index("threshold")
    st.line_chart(curve)

# ---------------- Tab 3: model card ----------------
with tab_card:
    sc = models.evaluate(test[TARGET], p_test)
    st.markdown(f"""
**Model**: LightGBM gradient boosting on 25 features (6 months of repayment status, bills, payments, plus utilisation and pay-ratio features).
**Test ROC-AUC** {sc['ROC-AUC']:.3f} · **KS** {sc['KS']:.3f} · **Brier** {sc['Brier']:.3f} on 7,500 held-out customers.
**Threshold** {default_threshold:.2f}, chosen to minimise expected cost with a missed defaulter costing 5x a wrongly declined good customer.
**Not used as features**: {", ".join(SENSITIVE)}. They are used only for the fairness audit.
**Known gaps**: under-25s are approved less often, partly because credit limit acts as a proxy for age. See notebook 04.
**Data**: UCI dataset 350, Taiwan 2005, CC BY 4.0. Not suitable for real lending decisions.
""")
