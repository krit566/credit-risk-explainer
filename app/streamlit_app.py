"""Credit Quest: the credit risk explainer as a seven-level game.

Run from the repo root:  streamlit run app/streamlit_app.py

Each level is one part of the project. Finishing a level's mission unlocks a badge and XP.
All the real work happens in the credit_risk package; this file only draws the screens.
"""
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

import streamlit as st

import ui

st.set_page_config(page_title="Credit Quest · credit risk explainer", page_icon="💜", layout="wide")
ui.init_state()
ui.inject_css()
loading = st.empty()
loading.info("💜 Loading Credit Quest... the first start can take up to a minute while the models load.")

# Heavy libraries (SHAP, LightGBM, scikit-learn) are imported after the message above is on screen,
# so the page is never blank while they load.
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

if find_spec("credit_risk") is None:      # the hosted copy does not install this repo as a package
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from credit_risk import early_warning as ew  # noqa: E402
from credit_risk import ethics, explain, fairness, letters, models, thin_file, vault_demo  # noqa: E402
from credit_risk.data import (BILLS, DATA_PATH, FEATURES, PAY_STATUS, PAYMENTS, SENSITIVE, TARGET,  # noqa: E402
                              clean, download, load_clean, readable_groups, split)

# ---------------- data and models (loaded once) ----------------
@st.cache_resource(show_spinner="Training the models (first run only)...")
def load_core():
    if not DATA_PATH.exists():
        download()
    df = load_clean()
    train, test = split(df)
    try:
        bundle, ew_bundle = models.load("gbm"), models.load("early_warning")
    except FileNotFoundError:
        from credit_risk import train as train_script
        train_script.main()
        bundle, ew_bundle = models.load("gbm"), models.load("early_warning")
    gbm = bundle["model"]
    p = models.predict_proba(gbm, test)
    test_ew = ew.add_trend_features(test)
    p_ew = ew_bundle["model"].predict_proba(test_ew[ew.EW_FEATURES])[:, 1]
    return dict(train=train, test=test, gbm=gbm, threshold=bundle["threshold"], p=p,
                explainer=explain.make_explainer(gbm), groups=readable_groups(test), test_ew=test_ew, p_ew=p_ew)


@st.cache_resource(show_spinner="Building the synthetic UPI data...")
def load_thin_file():
    upi = thin_file.generate(n=20000)
    tr, te = train_test_split(upi, test_size=0.25, stratify=upi["default"], random_state=42)
    lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)).fit(tr[thin_file.THIN_FEATURES], tr["default"])
    p_te = lr.predict_proba(te[thin_file.THIN_FEATURES])[:, 1]
    return dict(upi=upi, test=te, model=lr, p=p_te)


@st.cache_data(show_spinner="Running the ethics checks...")
def run_ethics_checks():
    c = load_core()
    test, p, thr, groups = c["test"], c["p"], c["threshold"], c["groups"]
    free = models.make_gbm([])                       # same model with no monotonic constraints, for comparison
    free.set_params(monotone_constraints=None)
    free.fit(c["train"][FEATURES], c["train"][TARGET])
    mono = {f: (ethics.monotonic_check(c["gbm"], test, f, d, step=s), ethics.monotonic_check(free, test, f, d, step=s))
            for f, d, s in [("PAY_0", 1, 1), ("MONTHS_LATE", 1, 1), ("PAY_RATIO_1", -1, 0.2)]}
    di = {col: fairness.summary(fairness.group_report(test[TARGET], p, groups[col], thr)) for col in SENSITIVE}
    eod = {col: ethics.equalized_odds_difference(test[TARGET], p, groups[col], thr) for col in SENSITIVE}
    full = load_clean()
    return dict(proxy=ethics.proxy_check(test), k_exact=ethics.k_anonymity(full),
                k_band=ethics.k_anonymity(full, band_age=True), mono=mono, di=di, eod=eod)


try:
    core = load_core()
except (OSError, ValueError) as err:          # no internet, or UCI is down or has changed the file
    print("Could not load the data:", err)
    loading.error("The training data could not be loaded from UCI. Please reload this page in a few minutes.")
    st.stop()
loading.empty()
level, player_slot = ui.sidebar()

STATUS_CHOICES = {"Paid in full": -1, "Paid the minimum or part": 0, "1 month late": 1,
                  "2 months late": 2, "3 or more months late": 3}
SHARE_CHOICES = {"All of it": 1.0, "About half": 0.5, "Only the minimum (about 10%)": 0.1, "Nothing": 0.0}


def reasons_and_fix(row: pd.Series, threshold: float):
    sv = explain.shap_values(core["explainer"], pd.DataFrame([row]))[0]
    return (sv, explain.top_reasons(row, sv, 3), explain.top_strengths(row, sv, 3),
            explain.counterfactual(core["gbm"], row, threshold))


def letter_block(reasons, cf, row, key: str):
    st.markdown("#### ✉️ The decline letter")
    c1, c2 = st.columns([1, 1])
    lang = c1.radio("Language", ["English", "हिन्दी (Hindi)"], horizontal=True, key=f"lang_{key}")
    # The hosted copy has no anthropic package, so visitors cannot run up an API bill
    use_llm = find_spec("anthropic") is not None and c2.toggle(
        "Write with Claude (needs ANTHROPIC_API_KEY)", value=False, key=f"llm_{key}")
    facts = letters.build_facts(reasons, cf, row, "hi" if lang.startswith("हिन्दी") else "en")
    out = letters.write_letter(facts, use_llm=use_llm)
    st.text_area("Letter", out["letter"], height=360, key=f"letter_{key}_{lang}_{use_llm}")
    note = f" ({out['note']})" if out.get("note") else ""
    check = "passed ✅" if not out["problems"] else f"problems: {out['problems']}"
    st.caption(f"Written by: {out['source']}{note}. Guardrail check: {check}")


def go_to(key: str):
    st.session_state.level = key


# =====================================================================
if level == "start":
    ui.hero("💜", "Credit Quest", "Seven levels, one credit model. Learn how a bank decides, explains and stays fair.")
    left, right = st.columns([3, 2])
    with left:
        st.markdown("### How to play")
        st.markdown("""
1. **Pick a level** in the left sidebar. Each level is one part of the project, so start at Level 1 and go down.
2. **Read the mission card** at the top of the level. It tells you what to do and which badge you win.
3. **Play with the controls.** Every slider and box changes the model's answer straight away.
4. **Collect badges.** Each badge is worth 100 XP. Your rank goes from *Trainee* to *Chief risk officer*.
5. **Stuck?** Each level has a *How this works* box that explains the idea in plain words.
""")
        st.markdown("### What the numbers mean")
        st.markdown("""
- **Risk of default**: the model's estimate that a customer will not pay next month. The white line on the meter is the **cut-off**: at or above it, the bank declines.
- **Credit health score (300-900)**: a friendly version of the same risk, shaped like an Indian credit score. 650 and above means approved. It is a toy, not a CIBIL score.
- **Disparate impact**: lowest group approval rate divided by the highest. Below 0.8 is a fairness red flag.
- **Lift**: how much more likely someone on a watchlist is to default than an average customer.
""")
    with right:
        st.markdown("### Levels")
        for key, emoji, title in ui.LEVELS[1:]:
            b_emoji, b_name, how = ui.BADGES[key]
            done = key in st.session_state.badges
            ui.card(f"{emoji} {title}", f"<div class='muted'>{'✅ ' if done else ''}{b_emoji} {b_name}: {how}</div>",
                    "done" if done else "")
        st.button("▶ Start Level 1", type="primary", on_click=go_to, args=("selfcheck",))

# =====================================================================
elif level == "selfcheck":
    ui.hero("📝", "Level 1 · Credit self-check",
            "Answer a few questions about your card. See your risk, where you went wrong, and how to fix it.")
    ui.mission("Fill in the questionnaire and press 'Check my credit health'.", "selfcheck" in st.session_state.badges, "selfcheck")
    st.caption("🔒 We never ask your age, gender, education or marital status. The model does not use them.")

    with st.form("questionnaire"):
        st.markdown("#### About your card (amounts in NT$, as in the training data)")
        c1, c2 = st.columns(2)
        limit = c1.number_input("1. What is your credit limit?", 10000, 1000000, 100000, step=10000)
        bill_now = c2.number_input("2. What is your current outstanding bill?", 0, 1000000, 60000, step=1000)
        typical_bill = c1.number_input("3. What is your usual monthly bill?", 0, 1000000, 50000, step=1000)
        paid_last = c2.number_input("4. How much did you pay last month?", 0, 1000000, 5000, step=1000)
        share = st.radio("5. Usually, how much of your bill do you pay?", list(SHARE_CHOICES), index=2, horizontal=True)
        st.markdown("#### Your last six months")
        m1, m2, m3 = st.columns(3)
        s_sep = m1.selectbox("6. September (latest)", list(STATUS_CHOICES), index=2)
        s_aug = m2.selectbox("7. August", list(STATUS_CHOICES), index=3)
        s_jul = m3.selectbox("8. July", list(STATUS_CHOICES), index=1)
        s_old = st.selectbox("9. April to June, in general", list(STATUS_CHOICES), index=1)
        submitted = st.form_submit_button("💜 Check my credit health", type="primary")

    if submitted:
        st.session_state.answers = dict(limit=limit, bill_now=bill_now, typical_bill=typical_bill, paid_last=paid_last,
                                        share=share, status=[s_sep, s_aug, s_jul, s_old, s_old, s_old])
        ui.award("selfcheck")

    if "answers" in st.session_state:
        a = st.session_state.answers
        row = {"LIMIT_BAL": a["limit"]}
        for col, s in zip(PAY_STATUS, a["status"]):
            row[col] = STATUS_CHOICES[s]
        row["BILL_AMT1"] = a["bill_now"]
        for col in BILLS[1:]:
            row[col] = a["typical_bill"]
        row["PAY_AMT1"] = a["paid_last"]
        for col in PAYMENTS[1:]:
            row[col] = SHARE_CHOICES[a["share"]] * a["typical_bill"]
        row = clean(pd.DataFrame([row])).iloc[0]          # adds utilisation, pay ratios, months late
        thr = core["threshold"]
        prob = float(core["gbm"].predict_proba(pd.DataFrame([row[FEATURES]]))[:, 1][0])
        # Toy score: the cut-off sits at 650, so every approval scores 650+ and every decline below it
        score = 650 + 250 * (thr - prob) / thr if prob < thr else 650 - 350 * (prob - thr) / (1 - thr)
        score = int(np.clip(round(score), 300, 900))
        band = "Excellent" if score >= 750 else "Good" if score >= 650 else "Fair" if score >= 550 else "Needs work"

        st.divider()
        c1, c2 = st.columns([1, 2])
        with c1:
            st.markdown(f'<div class="muted">Credit health score</div><div class="big">{score}</div>'
                        f'<div class="muted">{band} · toy score, not a CIBIL score</div>', unsafe_allow_html=True)
        with c2:
            ui.risk_meter(prob, thr)
            st.markdown(f"**Decision: {'❌ Declined' if prob >= thr else '✅ Approved'}**")

        sv, reasons, strengths, cf = reasons_and_fix(row, thr)
        w, r = st.columns(2)
        with w:
            st.markdown("#### 🔻 Where you went wrong")
            if reasons:
                for x in reasons:
                    ui.card(x["text"], f"<div class='muted'>pushed your risk up by {x['impact']:.2f} (log-odds)</div>", "bad")
            else:
                st.write("Nothing is pushing your risk up. Well done!")
        with r:
            st.markdown("#### 💚 What you are doing right")
            for x in strengths:
                ui.card(x["text"], f"<div class='muted'>pulled your risk down by {-x['impact']:.2f}</div>", "good")
        if prob >= thr:
            st.markdown("#### 🛠️ Your fix-it plan")
            if cf:
                for s in cf["steps"]:
                    ui.card("Step: " + s)
                st.caption(f"With these steps your risk would drop to about {cf['new_probability']:.0%}, under the {thr:.0%} cut-off.")
            else:
                st.write("No small change is enough yet. Paying every bill on time for several months is the strongest lever.")
            letter_block(reasons, cf, row, "self")
        with st.expander("How this works"):
            st.write("Your answers are turned into the same 25 features the model was trained on. SHAP splits your risk into a "
                     "push from each feature: red cards pushed it up, green cards pulled it down. The fix-it plan is the easiest "
                     "combination of realistic actions that gets you under the cut-off.")

# =====================================================================
elif level == "detective":
    ui.hero("🔍", "Level 2 · Risk detective", "Investigate a real declined customer and find what would change the decision.")
    test, p, thr0 = core["test"], core["p"], core["threshold"]
    declined_idx = np.where(p >= thr0)[0]
    left, right = st.columns([1, 2])
    with left:
        pick = st.number_input(f"Case file number (0 to {len(declined_idx) - 1})", 0, len(declined_idx) - 1, 3)
        base = test.iloc[declined_idx[pick]].copy()
        st.markdown("#### Change the evidence")
        help_ = "-2 no spending, -1 paid in full, 0 paid minimum, 1-8 months late"
        row = base.copy()
        row["PAY_0"] = st.slider("September status", -2, 8, int(base["PAY_0"]), help=help_)
        row["PAY_2"] = st.slider("August status", -2, 8, int(base["PAY_2"]), help=help_)
        row["PAY_3"] = st.slider("July status", -2, 8, int(base["PAY_3"]), help=help_)
        row["BILL_AMT1"] = st.number_input("September bill (NT$)", -50000, 1000000, int(base["BILL_AMT1"]), step=1000)
        row["PAY_AMT1"] = st.number_input("September payment (NT$)", 0, 1000000, int(base["PAY_AMT1"]), step=1000)
        row["LIMIT_BAL"] = st.number_input("Credit limit (NT$)", 10000, 1000000, int(base["LIMIT_BAL"]), step=10000)
    row = clean(pd.DataFrame([row])).iloc[0]
    prob = float(core["gbm"].predict_proba(pd.DataFrame([row[FEATURES]]))[:, 1][0])
    approved = prob < thr0
    if approved:
        ui.award("detective")
    with right:
        ui.mission(f"Case {pick} was declined. Change the evidence until the decision flips to APPROVE.",
                   "detective" in st.session_state.badges, "detective")
        ui.risk_meter(prob, thr0)
        c1, c2 = st.columns(2)
        c1.metric("Decision now", "✅ APPROVE" if approved else "❌ DECLINE")
        c2.metric("What really happened (data)", "Defaulted" if base[TARGET] == 1 else "Paid")
        sv, reasons, strengths, cf = reasons_and_fix(row, thr0)
        st.markdown("#### Clues: what pushed the score")
        contrib = pd.Series(sv, index=FEATURES)
        ui.signed_bars(contrib.reindex(contrib.abs().sort_values(ascending=False).index[:8]))
        st.caption("SHAP values in log-odds: how far each feature moved this customer's risk.")
        if not approved:
            with st.expander("💡 Hint: the model's own suggestion"):
                st.write("\n".join(f"- {s}" for s in cf["steps"]) if cf else "No small change is enough for this case.")
            letter_block(reasons, cf, row, "detective")

# =====================================================================
elif level == "fairness":
    ui.hero("⚖️", "Level 3 · Fairness guardian", "Move the cut-off and choose a fix. Watch fairness and cost trade off.")
    test, p, thr0, groups = core["test"], core["p"], core["threshold"], core["groups"]
    y = test[TARGET].to_numpy()
    base_cost = models.expected_cost(y, p, thr0)
    c1, c2, c3 = st.columns(3)
    col = c1.selectbox("Group to audit (never a model feature)", SENSITIVE, index=3)
    thr = c2.slider("Cut-off", 0.05, 0.60, float(thr0), 0.01)
    fix = c3.radio("Fix", ["None", "Equal false-decline rates"],
                   help="Per-group cut-offs so good payers in every group are wrongly declined equally often")
    if fix == "None":
        decline = p >= thr
    else:
        target_fpr = float((p[y == 0] >= thr).mean())
        per = fairness.group_thresholds(y, p, groups[col], target_fpr)
        decline = p >= groups[col].map(per).to_numpy()
    report = fairness.group_report(y, decline.astype(float), groups[col], 0.5)
    report["auc"] = fairness.group_report(y, p, groups[col], thr)["auc"]
    s = fairness.summary(report)
    cost = models.expected_cost(y, decline.astype(float), 0.5)
    won = col == "AGE" and s["disparate_impact"] >= 0.8 and cost <= base_cost + 0.005
    if won:
        ui.award("fairness")
    ui.mission(f"Audit AGE. Get disparate impact to 0.80 or more while keeping cost at or below {base_cost + 0.005:.3f}.",
               "fairness" in st.session_state.badges, "fairness")
    m1, m2, m3 = st.columns(3)
    m1.metric("Disparate impact", f"{s['disparate_impact']:.2f}", help="0.8 or more passes the four-fifths rule")
    m2.metric("Gap: good payers wrongly declined", f"{s['equal_opportunity_gap'] * 100:.1f} pts")
    m3.metric("Expected cost per applicant", f"{cost:.3f}", delta=f"{cost - base_cost:+.3f}", delta_color="inverse")
    for w in fairness.flag(s):
        st.warning(w)
    chart = report[["approval_rate", "fpr"]].rename(columns={"approval_rate": "Approved", "fpr": "Good payers declined"})
    st.bar_chart(chart, stack=False, color=[ui.MAUVE, "#D8A7B1"])
    st.dataframe(report.drop(columns=["mean_score"]).style.format(
        {c: "{:.1%}" for c in ["default_rate", "approval_rate", "tpr", "fpr"]} | {"auc": "{:.3f}"}))
    with st.expander("How this works"):
        st.write("Approval rate and false-decline rate are computed for each group after scoring. The fix sets a different "
                 "cut-off per group. It closes the gap here at almost no cost, but using a protected attribute at decision "
                 "time is illegal in many countries, so in real life this is a policy and legal decision. Groups under 200 "
                 "people are left out of the headline numbers.")

# =====================================================================
elif level == "radar":
    ui.hero("📡", "Level 4 · Early-warning radar", "It is the end of June. Spot who will default in October, four months early.")
    t, pe = core["test_ew"], core["p_ew"]
    clean_mask = ew.currently_clean(t).to_numpy()
    y = t[TARGET].to_numpy()

    st.markdown("### 🎮 Mini-game: who will default?")
    ui.mission("Both customers were never late from April to June. Pick the one who defaults in October.",
               "radar" in st.session_state.badges, "radar")
    new_pair = st.button("🔀 New pair")
    if new_pair or "pair" not in st.session_state:
        rng = np.random.default_rng()
        active = (t[["BILL_AMT4", "BILL_AMT5", "BILL_AMT6"]] > 1000).all(axis=1).to_numpy()   # skip empty accounts
        risky = np.where(clean_mask & active & (pe >= np.quantile(pe[clean_mask], 0.6)))[0]
        a, b = rng.choice(risky[y[risky] == 1]), rng.choice(risky[y[risky] == 0])
        st.session_state.pair = [int(i) for i in rng.permutation([a, b])]
        st.session_state.guess = None
    pair = st.session_state.pair
    for name, i, c in zip("AB", pair, st.columns(2)):
        r = t.iloc[i]
        with c:
            ui.card(f"Customer {name}",
                    f"<div class='muted'>Limit NT${r['LIMIT_BAL']:,.0f} · paid {r['EW_PAY_RATIO']:.0%} of recent bills</div>")
            lim = max(r["LIMIT_BAL"], 1)
            trend = pd.DataFrame({"Bill ÷ limit": [r["BILL_AMT6"] / lim, r["BILL_AMT5"] / lim, r["BILL_AMT4"] / lim],
                                  "Payment ÷ limit": [r["PAY_AMT6"] / lim, r["PAY_AMT5"] / lim, r["PAY_AMT4"] / lim]},
                                 index=["1 Apr", "2 May", "3 Jun"])
            st.line_chart(trend, height=180, color=[ui.MAUVE, "#7FB7A4"])
            if st.button(f"Customer {name} will default", key=f"guess_{name}"):
                st.session_state.guess = i
    if st.session_state.get("guess") is not None:
        g = st.session_state.guess
        truth = "AB"[[y[i] for i in pair].index(1)]
        model_pick = "AB"[int(np.argmax(pe[pair]))]
        if y[g] == 1:
            st.success(f"🎉 Correct! Customer {truth} defaulted. The model gave A {pe[pair[0]]:.0%} and B {pe[pair[1]]:.0%} risk, "
                       f"so it would have picked {model_pick}.")
            ui.award("radar")
        else:
            st.error(f"Not this time: customer {truth} defaulted. The model gave A {pe[pair[0]]:.0%} and B {pe[pair[1]]:.0%} "
                     f"risk, so it would have picked {model_pick}. Try a new pair.")

    st.divider()
    st.markdown("### 📋 This month's watchlist")
    share = st.slider("How many customers can the team call? (share of all customers, riskiest first)", 0.02, 0.30, 0.10, 0.01)
    only_clean = st.toggle("Only customers with a clean record (the hard cases)", value=True)
    mask = clean_mask if only_clean else np.ones(len(t), bool)
    m = ew.watchlist_metrics(y[mask], pe[mask], share)
    k1, k2, k3 = st.columns(3)
    k1.metric("Customers on the list", m["watchlist_size"])
    k2.metric("Share who really default", f"{m['precision']:.0%}", help=f"Average customer: {m['base_rate']:.0%}")
    k3.metric("Lift", f"{m['lift']:.1f}x")
    sub = t[mask].assign(risk=pe[mask], defaulted=y[mask]).sort_values("risk", ascending=False).head(m["watchlist_size"])
    view = pd.DataFrame({
        "risk": sub["risk"].to_numpy(),
        "bill trend (Apr→Jun)": [[r.BILL_AMT6, r.BILL_AMT5, r.BILL_AMT4] for r in sub.itertuples()],
        "limit": sub["LIMIT_BAL"].to_numpy(),
        "paid share": sub["EW_PAY_RATIO"].to_numpy(),
    })
    if st.toggle("Reveal what happened in October"):
        view["defaulted in Oct"] = np.where(sub["defaulted"].to_numpy() == 1, "yes", "no")
    st.dataframe(view.head(200), hide_index=True, column_config={
        "risk": st.column_config.ProgressColumn("risk", min_value=0.0, max_value=1.0, format="%.2f"),
        "bill trend (Apr→Jun)": st.column_config.LineChartColumn("bill trend (Apr→Jun)"),
        "limit": st.column_config.NumberColumn("limit (NT$)", format="%d"),
        "paid share": st.column_config.ProgressColumn("paid share", min_value=0.0, max_value=1.0, format="%.2f"),
    })
    with st.expander("How this works"):
        st.write("This model only sees April, May and June, so it gives about four months of warning. It also uses trends: "
                 "is the bill rising, are payments shrinking, is lateness creeping in. It is judged by lift: how much richer "
                 "in future defaulters the list is than a random list of the same size.")

# =====================================================================
elif level == "thinfile":
    ui.hero("🌱", "Level 5 · Thin-file pioneer", "No credit history? Score an applicant from their UPI habits instead.")
    st.warning("SYNTHETIC DATA: the UPI applicants here are generated by code. This level shows the method, not real-world accuracy.")
    tf = load_thin_file()
    lr, te, p_te = tf["model"], tf["test"], tf["p"]
    tol = st.slider("Bank's risk tolerance: highest default rate it accepts among approved people", 0.05, 0.15, 0.10, 0.01)
    budget = thin_file.approvals_at_risk_budget(te["default"], p_te, tol)
    cutoff = float(np.sort(p_te)[max(budget["approved"] - 1, 0)])
    per_1000 = round(1000 * budget["approval_rate"])
    ui.card(f"Out of 1,000 applicants with no credit history, {per_1000} can now be approved",
            f"<div class='muted'>Today all 1,000 are rejected. At a {tol:.0%} risk tolerance the score approves "
            f"{per_1000}, and their default rate stays at {budget['default_rate_of_approved']:.1%}.</div>", "good")

    ui.mission("Build an applicant whose UPI habits get them approved.", "thinfile" in st.session_state.badges, "thinfile")
    a = tf["upi"][thin_file.THIN_FEATURES].median()
    c1, c2 = st.columns(2)
    a["bill_on_time_rate"] = c1.slider("Bills paid on time (share)", 0.0, 1.0, 0.5, 0.05)
    a["inflow_regularity"] = c1.slider("Salary-like income (0 = random days, 1 = same day every month)", 0.0, 1.0, 0.4, 0.05)
    a["bounce_count"] = c1.slider("Failed autopays in 6 months", 0, 6, 2)
    a["low_balance_days"] = c2.slider("Days per month with a near-zero balance", 0, 30, 10)
    a["spend_to_inflow"] = c2.slider("Spending ÷ income", 0.2, 1.8, 1.0, 0.05)
    a["months_active"] = c2.slider("Months using UPI", 1, 60, 12)
    pa = float(lr.predict_proba(pd.DataFrame([a[thin_file.THIN_FEATURES]]))[:, 1][0])
    ui.risk_meter(pa, cutoff)
    ok = pa <= cutoff
    st.markdown(f"**Decision: {'✅ Approved' if ok else '❌ Not yet'}**")
    if ok:
        ui.award("thinfile")
    coef = pd.Series(lr[-1].coef_[0], index=thin_file.THIN_FEATURES).sort_values()
    st.markdown("#### What the score listens to")
    ui.signed_bars(coef, "more = riskier", "more = safer")
    with st.expander("How this works"):
        st.write("A hidden 'discipline' trait drives both the generated UPI habits and repayment. A logistic regression learns "
                 "from the visible habits only. In real life the data would come with the customer's consent through RBI's "
                 "Account Aggregator framework, and the score would need its own fairness audit.")

# =====================================================================
elif level == "ethics":
    ui.hero("🛡️", "Level 6 · Ethics council", "Twelve checks that keep the model lawful, fair and honest. Run them live.")
    ui.mission("Press the button to run every check.", "ethics" in st.session_state.badges, "ethics")
    if st.button("🛡️ Run all ethics checks", type="primary") or "ethics" in st.session_state.badges:
        e = run_ethics_checks()
        ui.award("ethics")
        proxy = e["proxy"]
        mono_ok = all(v[0] == 0 for v in e["mono"].values())
        facts_ok = ethics.letter_inputs_are_clean({"lang": "en", "reasons": ["You paid late in 2 of the last 6 months"], "steps": []})
        bad_caught = bool(letters.check_letter("Dear Applicant, as a female customer with NT$99,999 owed you are declined.",
                                               {"lang": "en", "reasons": [], "steps": []}))
        di, eod = e["di"], e["eod"]
        checks = [
            ("✅", "1. Licence and consent", "CC BY 4.0, anonymised, no IDs. Raw data is never committed to git."),
            ("✅" if e["k_band"]["share_at_risk"] < 0.01 else "⚠️", "2. Re-identification (k-anonymity, k = 5)",
             f"Exact ages: {e['k_exact']['share_at_risk']:.1%} of people sit in groups smaller than 5. With age bands: "
             f"{e['k_band']['share_at_risk']:.1%}. So the app and reports only show age bands."),
            ("✅", "3. Sensitive columns are not features", "Sex, age, education and marital status are used only for this audit."),
            ("⚠️", "4. Proxy check", "Can the features predict the attribute? " + ", ".join(
                f"{k.split(' ')[0].title()} AUC {v:.2f}" for k, v in proxy["proxy_auc"].items())
             + f". Age is a strong proxy, mainly through {proxy.loc['AGE (under 25)', 'strongest_proxy']}."),
            ("✅" if di["SEX"]["disparate_impact"] >= 0.8 and di["MARRIAGE"]["disparate_impact"] >= 0.8 else "⚠️",
             "5a. Fairness by sex and marriage",
             f"Disparate impact {di['SEX']['disparate_impact']:.2f} and {di['MARRIAGE']['disparate_impact']:.2f}; "
             f"equalized-odds gaps {eod['SEX']:.2f} and {eod['MARRIAGE']:.2f}."),
            ("⚠️", "5b. Fairness by age and education",
             f"Age: disparate impact {di['AGE']['disparate_impact']:.2f}, equalized-odds gap {eod['AGE']:.2f}. Education: "
             f"{di['EDUCATION']['disparate_impact']:.2f} and {eod['EDUCATION']:.2f}. Flagged and explained; try Level 3."),
            ("✅", "6. Mitigation shown", "Per-group cut-offs close the age gap at almost no cost (Level 3). Shipping them is a legal decision."),
            ("✅" if mono_ok else "⚠️", "7. Monotonic constraints", "Share of customers whose risk moves the wrong way: " + "; ".join(
                f"{f}: {v[0]:.0%} with constraints vs {v[1]:.0%} without" for f, v in e["mono"].items())),
            ("✅", "8. Every decline is explained", "Top-3 SHAP reasons plus a counterfactual fix-it plan (Levels 1 and 2)."),
            ("✅" if facts_ok and bad_caught else "⚠️", "9. LLM guardrail",
             "The LLM only sees reasons and steps. A test letter mentioning gender and an invented amount was caught."),
            ("✅", "10. Human review", "Every letter offers review by a person within 30 days."),
            ("✅", "11. Synthetic data labelled", "Level 5 and notebook 07 say SYNTHETIC wherever results appear."),
        ]
        passed = sum(c[0] == "✅" for c in checks)
        st.progress(passed / len(checks), text=f"{passed} of {len(checks)} checks pass · {len(checks) - passed} flagged and explained")
        for icon, title, body in checks:
            ui.card(f"{icon} {title}", f"<div>{body}</div>", "good" if icon == "✅" else "bad")
        st.markdown("#### Proxy check detail")
        st.dataframe(proxy.style.format({"proxy_auc": "{:.3f}"}))
        with st.expander("📄 Model card"):
            sc = models.evaluate(core["test"][TARGET], core["p"])
            st.markdown(f"""
- **Model**: LightGBM, 25 features, monotonic constraints on lateness and share of bill paid.
- **Test**: ROC-AUC {sc['ROC-AUC']:.3f} · KS {sc['KS']:.3f} · Brier {sc['Brier']:.3f} on 7,500 customers.
- **Cut-off**: {core['threshold']:.2f}, from a 5:1 cost of a missed defaulter vs a wrongly declined good customer.
- **Not features**: {", ".join(SENSITIVE)}.
- **Data**: UCI Taiwan 2005, CC BY 4.0. **Use**: teaching only, not real lending.
""")
        st.caption("Full write-up: ETHICS.md and MODEL_CARD.md in the repo. India context: RBI FREE-AI framework (2025), DPDP Rules 2025.")

# =====================================================================
elif level == "vault":
    ui.hero("🔐", "Level 7 · Security lab", "Three lenders share one system. Try to break into each other's data.")
    ui.mission("Try all four break-ins. Each one is really carried out on the locked files.",
               "vault" in st.session_state.badges, "vault")
    if "vaults" not in st.session_state:
        with st.spinner("Locking each lender's customers in a separate vault..."):
            folder = tempfile.TemporaryDirectory(prefix="credit-quest-")     # removed when the session ends
            store, keys = vault_demo.set_up(Path(folder.name), core["train"])
            st.session_state.vaults = dict(folder=folder, store=store, keys=keys, results={}, models={})
    v = st.session_state.vaults
    names = vault_demo.LENDERS
    c1, c2 = st.columns(2)
    me = c1.selectbox("You work at", list(names), format_func=names.get)
    victim = c2.selectbox("You want to get into", [o for o in names if o != me], format_func=names.get)

    st.markdown("### 🥷 Break-in attempts")
    grid = [*st.columns(2), *st.columns(2)]       # two by two, so the text fits on smaller screens
    for (title, attack), col in zip(vault_demo.ATTACKS.items(), grid):
        with col:
            if st.button(title, key=f"attack_{attack.__name__}", width="stretch"):
                v["results"][title] = (*attack(v["store"], v["keys"], me, victim), names[me], names[victim])
            if title in v["results"]:
                blocked, what, who, target = v["results"][title]
                ui.card("🛑 Blocked" if blocked else "⚠️ Got in",
                        f"<div>{what}</div><div class='muted'>{who} against {target}</div>", "good" if blocked else "bad")
    if len(v["results"]) == len(vault_demo.ATTACKS) and all(r[0] for r in v["results"].values()):
        ui.award("vault")

    st.divider()
    mine, theirs = v["store"].open(me, v["keys"][me]), v["store"].open(victim, v["keys"][victim])
    a, b = st.columns(2)
    with a:
        st.markdown(f"### 👀 What you see in {names[me]}")
        table = mine.get_table("customers")
        st.dataframe(table[["LIMIT_BAL", "PAY_0", "BILL_AMT1", "PAY_AMT1"]].head(5), hide_index=True)
        st.caption(f"{len(table):,} customers, opened with your own key.")
    with b:
        st.markdown(f"### 🧱 What you see in {names[victim]}")
        st.code(theirs.path("customers").read_bytes()[:160].hex(" ", 2), language=None, wrap_lines=True)
        st.caption("The same kind of table, but this is all a thief who copies the file gets.")

    st.markdown(f"### 🧠 {names[me]}'s own model")
    st.write("Each lender trains on its own customers only. The model is locked in the same vault.")
    if st.button(f"Train {names[me]}'s model", type="primary"):
        with st.spinner("Training..."):
            booster = vault_demo.train_own_model(mine)
            v["models"][me] = models.evaluate(core["test"][TARGET], booster.predict(core["test"][FEATURES]))["ROC-AUC"]
    if v["models"]:
        for (org, auc), col in zip(v["models"].items(), st.columns(len(names))):
            col.metric(names[org], f"AUC {auc:.3f}", help="On the same 7,500 test customers, which no lender trained on")
        full = models.evaluate(core["test"][TARGET], core["p"])["ROC-AUC"]
        st.caption(f"For comparison, the main model trained on all 22,500 customers scores {full:.3f}.")

    st.markdown(f"### 📜 {names[me]}'s audit log")
    st.write("The log is sealed and has not been edited." if mine.audit.is_intact() else "⚠️ This log has been edited.")
    log = pd.DataFrame(mine.audit.entries())[["time", "action", "allowed"]].iloc[::-1]
    log["allowed"] = log["allowed"].map({True: "yes", False: "refused"})
    st.dataframe(log.head(12), hide_index=True)
    with st.expander("How this works"):
        st.write("Each lender's files are encrypted with that lender's own key, and that key is itself encrypted with a "
                 "master key kept away from the files. Every file is tied to one lender and one name, so moving or "
                 "changing it makes it unreadable. SECURITY.md lists what is protected and what is not yet.")

ui.player_card(player_slot)   # drawn last so badges won during this run already show
