"""Credit Quest: a bank panel, a customer panel with seven short games, a panel that connects them, and a dashboard.

Run from the repo root:  streamlit run app/streamlit_app.py

Each level is one part of the project, played by tapping. Finishing it wins up to three stars.
The numbers behind each level sit in the closed "🔬" box at the bottom, so nobody has to read them to play.
All the real work happens in the credit_risk package; this file only draws the screens.
"""
import sys
import tempfile
from importlib.util import find_spec
from itertools import combinations
from pathlib import Path

import streamlit as st

# A push updates the hosted files while the server keeps running, and it would go on using old copies of some of them.
# So when any project file has changed, all of them are forgotten together and imported again below.
ROOT = Path(__file__).resolve().parents[1]
versions = {str(f): f.stat().st_mtime_ns for folder in ("app", "src/credit_risk") for f in sorted((ROOT / folder).glob("*.py"))}
if getattr(sys, "credit_quest_versions", None) != versions:
    sys.credit_quest_versions = versions
    for name in [n for n in sys.modules if n in ("ui", "panels", "saving", "signin") or n.split(".")[0] == "credit_risk"]:
        del sys.modules[name]
    st.cache_resource.clear()
    st.cache_data.clear()

import ui  # noqa: E402

st.set_page_config(page_title="Credit Quest", page_icon="💜")
ui.init_state()
ui.draw(ui.CSS)
loading = st.empty()
loading.info("💜 Waking up the game... this can take a minute.")

# Heavy libraries (SHAP, LightGBM, scikit-learn) are imported after the message above is on screen,
# so the page is never blank while they load.
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

if find_spec("credit_risk") is None:      # the hosted copy does not install this repo as a package
    sys.path.insert(0, str(ROOT / "src"))

import panels  # noqa: E402
import saving  # noqa: E402
import signin  # noqa: E402

from credit_risk import early_warning as ew  # noqa: E402
from credit_risk import ethics, explain, fairness, letters, models, thin_file, vault_demo  # noqa: E402
from credit_risk.data import (BILLS, DATA_PATH, FEATURES, PAY_STATUS, PAYMENTS, RAW_FEATURES, SENSITIVE, TARGET,  # noqa: E402
                              clean, download, load_clean, readable_groups, split)

# ---------------- data and models (loaded once) ----------------
@st.cache_resource(show_spinner="Getting the game ready (first visit only)...")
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


@st.cache_resource(show_spinner="Getting ready...")
def load_thin_file():
    upi = thin_file.generate(n=20000)
    tr, te = train_test_split(upi, test_size=0.25, stratify=upi["default"], random_state=42)
    lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)).fit(tr[thin_file.THIN_FEATURES], tr["default"])
    p_te = lr.predict_proba(te[thin_file.THIN_FEATURES])[:, 1]
    return dict(upi=upi, test=te, model=lr, p=p_te)


@st.cache_data(show_spinner="Checking...")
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


FACES = 11                                     # faces for each age group in Level 3


@st.cache_data(show_spinner=False)
def fairness_story() -> dict:
    """Level 3's facts: how often good payers hear a wrong no, by age, before and after giving each age its own cut-off."""
    c = load_core()
    p, thr, y = c["p"], c["threshold"], c["test"][TARGET].to_numpy()
    young = pd.Series(c["groups"]["AGE"].to_numpy() == "<25", index=c["test"].index)
    lines = fairness.group_thresholds(y, p, young, float((p[y == 0] >= thr).mean()))
    declined = (p >= young.map(lines).to_numpy()).astype(float)
    before = fairness.group_report(y, p, young, thr)["fpr"].to_dict()
    after_fix = fairness.group_report(y, declined, young, 0.5)["fpr"].to_dict()
    return dict(before_rate=before, after_rate=after_fix, wrong={k: round(FACES * v) for k, v in before.items()},
                after={k: round(FACES * v) for k, v in after_fix.items()}, cost=models.expected_cost(y, p, thr),
                after_cost=models.expected_cost(y, declined, 0.5), all_yes_cost=models.expected_cost(y, np.zeros(len(y)), 0.5),
                report=fairness.group_report(y, p, c["groups"]["AGE"], thr))


def ethics_results():
    """Every check as (icon, title, what we found), and the proxy test in full."""
    e = run_ethics_checks()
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
         f"{di['EDUCATION']['disparate_impact']:.2f} and {eod['EDUCATION']:.2f}. Flagged and explained; see Level 3."),
        ("✅", "6. Mitigation shown", "Per-group cut-offs close the age gap at almost no cost (Level 3). Shipping them is a legal decision."),
        ("✅" if mono_ok else "⚠️", "7. Monotonic constraints", "Share of customers whose risk moves the wrong way: " + "; ".join(
            f"{f}: {v[0]:.0%} with constraints vs {v[1]:.0%} without" for f, v in e["mono"].items())),
        ("✅", "8. Every decline is explained", "Top-3 SHAP reasons plus a counterfactual fix-it plan (Levels 1 and 2)."),
        ("✅" if facts_ok and bad_caught else "⚠️", "9. LLM guardrail",
         "The LLM only sees reasons and steps. A test letter mentioning gender and an invented amount was caught."),
        ("✅", "10. Human review", "Every letter offers review by a person within 30 days."),
        ("✅", "11. Synthetic data labelled", "Level 5 and notebook 07 say SYNTHETIC wherever results appear."),
    ]
    return checks, proxy


try:
    core = load_core()
except (OSError, ValueError) as err:          # no internet, or UCI is down or has changed the file
    print("Could not load the data:", err)
    loading.error("The training data could not be loaded from UCI. Please reload this page in a few minutes.")
    st.stop()
loading.empty()
level = st.session_state.page
if st.session_state.pop("new_page", False):
    ui.scroll("document.querySelector('.stMain')?.scrollTo(0, 0)")
MOVES = {                                      # tappable moves, as the actions explain.apply_actions understands
    "🧹 Catch up": dict(bring_current=1),
    "📅 On time, 3 months": dict(on_time_months=3),
    "✂️ Halve the bill": dict(cut_balance=0.5),
    "💸 Pay in full": dict(pay_more=1.0),
}
FEATURE_GROUPS = {"⏰ Paying late": PAY_STATUS + ["MONTHS_LATE", "MAX_DELAY"], "💳 Card use": BILLS + ["UTIL_1", "UTIL_AVG"],
                  "🪙 Paying back": PAYMENTS + ["PAY_RATIO_1", "PAY_RATIO_AVG"], "📏 Card limit": ["LIMIT_BAL"]}


def risk_of(rows: list[pd.Series]) -> np.ndarray:
    return core["gbm"].predict_proba(clean(pd.DataFrame(rows))[FEATURES])[:, 1]


def after(row: pd.Series, *moves: str) -> pd.Series:
    actions = {}
    for m in moves:
        actions |= MOVES[m]
    return explain.apply_actions(row, **actions)


def grouped_pushes(row: pd.Series) -> pd.Series:
    sv = pd.Series(explain.shap_values(core["explainer"], clean(pd.DataFrame([row])))[0], index=FEATURES)
    return pd.Series({name: sv[cols].sum() for name, cols in FEATURE_GROUPS.items()})


def to_score(p: float) -> int:
    """Toy score: the cut-off sits at 650, so every approval scores 650 or more and every decline below it."""
    thr = core["threshold"]
    s = 650 + 250 * (thr - p) / thr if p < thr else 649 - 349 * (p - thr) / (1 - thr)
    return int(np.clip(round(s), 300, 900))


def dashboard_facts(row: pd.Series) -> dict:
    p = risk_of([row] + [after(row, m) for m in MOVES])
    gains = {m: to_score(q) - to_score(p[0]) for m, q in zip(MOVES, p[1:])}
    best = max(gains, key=gains.get)
    return dict(risk=float(p[0]), score=to_score(p[0]), line=core["threshold"], best=(best, gains[best]), pushes=grouped_pushes(row))


def model_details(row: pd.Series, key: str):
    """For the curious: the model's own explanation, and the letter a declined customer would get."""
    row = clean(pd.DataFrame([row])).iloc[0]
    sv = explain.shap_values(core["explainer"], pd.DataFrame([row]))[0]
    contrib = pd.Series(sv, index=FEATURES)
    ui.signed_bars(contrib.reindex(contrib.abs().sort_values(ascending=False).index[:8]))
    st.caption("SHAP values in log-odds: how far each feature moved this customer's risk.")
    if risk_of([row])[0] < core["threshold"]:
        return
    st.markdown("**✉️ The letter this customer would get**")
    lang = st.radio("Language", ["English", "हिन्दी (Hindi)"], horizontal=True, key=f"lang_{key}", label_visibility="collapsed")
    # The hosted copy has no anthropic package, so visitors cannot run up an API bill
    use_llm = find_spec("anthropic") is not None and st.toggle("Write with Claude (needs ANTHROPIC_API_KEY)", key=f"llm_{key}")
    facts = letters.build_facts(explain.top_reasons(row, sv, 3), explain.counterfactual(core["gbm"], row, core["threshold"]),
                                row, "hi" if lang.startswith("हिन्दी") else "en")
    out = letters.write_letter(facts, use_llm=use_llm)
    with st.container(border=True):
        st.text(out["letter"])
    note = f" ({out['note']})" if out.get("note") else ""
    st.caption(f"Written by: {out['source']}{note}. Guardrail check: {'passed' if not out['problems'] else out['problems']}")


# =====================================================================
if level == "home":
    ui.home(signin.door)
elif level == "game":
    ui.game()
elif level == "bank":
    panels.bank()
elif level == "connect":
    panels.join()
elif level == "dashboard":
    panels.dashboard(dashboard_facts)
elif level == "signin":
    signin.page(dashboard_facts)

# =====================================================================
elif level == "selfcheck":
    ui.level_top(level, "Your answers go to the same computer that scores the bank's customers. It never asks your age or gender. "
                        "650 or more is a yes.")
    QUESTIONS = [
        ("limit", "How big is your card limit?", "The limit is the most you can spend on the card.", {"🐣 Small": 50000, "🐥 Medium": 150000, "🦅 Big": 400000}),
        ("use", "How much of it do you use?", "Say your limit is 100. Spending 50 is about half.", {"🌱 A little": 0.1, "🌗 About half": 0.5, "🔥 Nearly all": 0.95}),
        ("share", "How much of the bill do you pay?", "Each month a bill comes. The minimum is the least you must pay.", {"💯 All of it": 1.0, "✂️ Half": 0.5, "🤏 The minimum": 0.1, "🙈 Nothing": 0.0}),
        # months late for September back to April
        ("late", "Paid late in the last 6 months?", "Every bill has a last date. Late means paying after it.", {"😇 Never": (0, 0, 0, 0, 0, 0), "😬 Once": (0, 0, 1, 0, 0, 0),
                                                     "😰 A few times": (1, 2, 0, 0, 2, 0), "🚨 I'm late now": (2, 2, 2, 0, 0, 0)}),
    ]
    g = ui.play(level, answers={}, tried=[])
    a = g["answers"]
    if len(a) < len(QUESTIONS):
        key, question, tip, options = QUESTIONS[len(a)]
        ui.say(tip, "talk", question)
        chosen = {k: next(n.split(" ", 1)[1] for n, v in opts.items() if v == a[k]) for k, _, _, opts in QUESTIONS if k in a}
        ui.credit_card(chosen.get("limit", "?"), a.get("use"), chosen.get("share", "?").lower(), a.get("late"))
        with ui.act(), st.container(key="tiles"):
            names = list(options)
            for i in range(0, len(names), 2 if len(names) == 4 else 3):
                group = names[i:i + (2 if len(names) == 4 else 3)]
                for name, c in zip(group, st.columns(len(group))):
                    c.button(name.replace(" ", "  \n", 1), key=f"{key}_{name}", width="stretch", on_click=a.__setitem__, args=(key, options[name]))
        ui.dots(["🟣"] * len(a), len(QUESTIONS))
    else:
        bill = a["limit"] * a["use"]
        status = [-1 if s == 0 and a["share"] == 1 else s for s in a["late"]]        # -1 means paid in full
        row = pd.Series({"LIMIT_BAL": a["limit"], **dict(zip(PAY_STATUS, status)), **dict.fromkeys(BILLS, bill),
                         **dict.fromkeys(PAYMENTS, bill * a["share"])}, dtype=float)
        scores = [to_score(p) for p in risk_of([row] + [after(row, m) for m in MOVES])]
        start, gains = scores[0], {m: s - scores[0] for m, s in zip(MOVES, scores[1:])}
        helpful = {m: gain for m, gain in gains.items() if gain >= 5}
        last = g["tried"][-1] if g["tried"] else None
        now = start + helpful.get(last, 0)
        ui.score_dial(now)
        ui.verdict(now >= 650, "the bank would lend to you" if now >= 650 else "not yet")
        best = max(helpful, key=helpful.get) if helpful else None
        if last:
            ui.say(f"+{helpful[last]} points! Another one is stronger.", "think", "Tap a stronger one")
        elif now >= 650:
            ui.say("650 or more is a yes!", "cheer", "Tap the strongest power-up")
        else:
            ui.say("Under 650 is a no. We can fix it!", "oops", "Tap the strongest power-up")
        solved = any(helpful[m] == helpful[best] for m in g["tried"]) if best else True
        with st.container() if solved else ui.act():
            for pair in (list(helpful)[:2], list(helpful)[2:]):
                for m, c in zip(pair, st.columns(2)):
                    tried = m in g["tried"]
                    c.button(f"{m}  **+{helpful[m]}**" if tried else m, key=f"up_{m}", width="stretch", disabled=tried or solved,
                             on_click=g["tried"].append, args=(m,))
        if best is None:
            ui.win(level, 3, "Top habits! No power-up can add much to your score.")
        elif solved:
            turn = next(i for i, m in enumerate(g["tried"]) if helpful[m] == helpful[best])
            ui.win(level, max(1, 3 - turn), f"{best} is your best move: +{helpful[best]} points.")
        with st.expander("🔬 Why this score?"):
            ui.pushes(grouped_pushes(row))
            model_details(row, "self")

# =====================================================================
elif level == "detective":
    ui.level_top(level, "Two of the four moves together push the face past the gate. The thumbs show what the computer liked and disliked.")

    @st.cache_data(show_spinner="Opening the case files...")
    def flip_cases(want: int = 8) -> list[int]:
        """Real declined customers whose decision flips with two moves, but never with one."""
        found = []
        for i in np.where(core["p"] >= core["threshold"])[0]:
            row = core["test"].loc[i, RAW_FEATURES].astype(float)
            options = [(m,) for m in MOVES] + list(combinations(MOVES, 2))
            yes = risk_of([after(row, *o) for o in options]) < core["threshold"]
            if not yes[:len(MOVES)].any() and yes[len(MOVES):].any():
                found.append(int(i))
            if len(found) == want:
                break
        return found

    cases = flip_cases()
    g = ui.play(level, picks=[], tries=0)
    number = st.session_state.setdefault("case", 0)
    row = core["test"].loc[cases[number % len(cases)], RAW_FEATURES].astype(float)

    def pick(move: str):
        if move in g["picks"] and len(g["picks"]) == 1:
            g["picks"] = []
            return
        g["picks"] = [move] if len(g["picks"]) == 2 else g["picks"] + [move]
        g["tries"] += len(g["picks"]) == 2

    full = len(g["picks"]) == 2
    p_now = float(risk_of([after(row, *g["picks"]) if full else row])[0])
    flipped = p_now < core["threshold"]
    if not g["picks"]:
        ui.say("Push the face past the gate!", "talk", "Tap 2 moves")
    elif not full:
        ui.say("Good!", "hello", "Tap 1 more")
    elif g["tries"] >= 3:
        pairs = list(combinations(MOVES, 2))
        right = pairs[int(np.argmin(risk_of([after(row, *pair) for pair in pairs])))]
        ui.say(f"Psst! {right[0]} is part of the answer.", "think", "Tap 2 other moves")
    else:
        closer = p_now < risk_of([row])[0] - 0.01
        ui.say("Closer!" if closer else "That didn't help.", "oops", "Tap 2 other moves")
    ui.risk_road(p_now, core["threshold"], was=float(risk_of([row])[0]))
    ui.slots(g["picks"], 2)
    with ui.act():
        for pair in (list(MOVES)[:2], list(MOVES)[2:]):
            for m, c in zip(pair, st.columns(2)):
                c.button(m, key=f"move_{m}", width="stretch", type="primary" if m in g["picks"] else "secondary",
                         disabled=flipped, on_click=pick, args=(m,))
    if flipped:
        ui.win(level, max(1, 4 - g["tries"]), "You did it! A good bank always tells you how to turn a no into a yes.")
        def new_case():
            st.session_state.case = number + 1
            ui.again(level)
        st.button("🗂️ Another customer", width="stretch", on_click=new_case)
    with st.expander("🔬 Inside the computer's decision"):
        ui.pushes(grouped_pushes(row))
        model_details(row, "detective")

# =====================================================================
elif level == "fairness":
    ui.level_top(level, "Each face stands for 1 in 11 real people from 2005 who paid the bank back. "
                        "Tap the sad ones first, then pick a way to make it fair.")
    f = fairness_story()
    g = ui.play(level)
    if "crowd" not in g:                       # who is standing where: (under 25?, heard a wrong no?)
        crowd = [(young, i < f["wrong"][young]) for young in (True, False) for i in range(FACES)]
        g.update(crowd=[crowd[i] for i in np.random.default_rng().permutation(len(crowd))], found=[], tried=[])
    sad = [i for i, (_, wrong_no) in enumerate(g["crowd"]) if wrong_no]
    found = {young: sum(g["crowd"][i][0] == young for i in g["found"]) for young in (True, False)}
    fixed = "same" in g["tried"]

    if len(g["found"]) < len(sad):
        ui.say(f"They all paid back, but {len(sad)} heard no!" if not g["found"] else f"Yes! {len(sad) - len(g['found'])} to go.",
               "oops" if not g["found"] else "cheer", "Tap every sad face")
        with st.container(key="crowd", horizontal=True, horizontal_alignment="center"):
            for i, (_, wrong_no) in enumerate(g["crowd"]):
                waiting = wrong_no and i not in g["found"]
                st.button("😢" if waiting else "😀", key=f"face_{i}", width=58, disabled=not waiting,
                          on_click=g["found"].append, args=(i,))
        ui.ages({young: "😀" * n for young, n in found.items()}, "yes, thanks to you")
    elif not fixed:
        last = g["tried"][-1] if g["tried"] else None
        ui.say({None: f"{found[True]} were under 25, only {found[False]} older. Unfair!",
                "hide": "It was already hidden! The computer guesses from clues, like a small card limit.",
                "all": f"The bank would lose about {f['all_yes_cost'] / f['cost']:.0f} times as much money!"}[last],
               "oops" if last else "think", "Tap another fix" if last else "Tap a way to fix it")
        ui.ages({young: "😢" * n for young, n in found.items()}, "wrong no")
        fixes = ui.act()
        for key, label in (("hide", "🙈 Hide everyone's age"), ("all", "🎁 Say yes to everyone"),
                           ("same", "⚖️ Same chance for good payers of any age")):
            fixes.button(label, key=f"fix_{key}", width="stretch", disabled=key in g["tried"], on_click=g["tried"].append, args=(key,))
    else:
        ui.ages({young: "😢" * n for young, n in f["after"].items()}, "wrong no")
        ui.win(level, 4 - len(g["tried"]), "Now both ages get the same chance, and the bank loses no extra money! Mistakes still happen, but fairly.")
    with st.expander("🔬 The numbers, and a legal catch"):
        st.write(f"Of the people who really paid back, the model wrongly declines **{f['before_rate'][True]:.0%}** of those under 25 and "
                 f"**{f['before_rate'][False]:.0%}** of the rest. With a separate cut-off for each age group, both are about "
                 f"**{f['after_rate'][True]:.0%}**, and the cost per applicant goes from {f['cost']:.3f} to {f['after_cost']:.3f}.")
        st.write("Using age to decide is illegal in many countries, even to be fairer, so a real bank would need legal advice first.")
        st.dataframe(f["report"].drop(columns=["mean_score"]).style.format(
            {c: "{:.1%}" for c in ["default_rate", "approval_rate", "tpr", "fpr"]} | {"auc": "{:.3f}"}))

# =====================================================================
elif level == "radar":
    ui.level_top(level, "These are real customers from 2005. Both paid on time from April to June. One stopped paying in October. "
                        "The computer sees the same three months as you.")
    ROUNDS = 5
    t, pe = core["test_ew"], core["p_ew"]
    y = t[TARGET].to_numpy()
    clean_mask = ew.currently_clean(t).to_numpy()

    def deal() -> list[list[int]]:
        rng = np.random.default_rng()
        active = (t[["BILL_AMT4", "BILL_AMT5", "BILL_AMT6"]] > 1000).all(axis=1).to_numpy()      # skip empty accounts
        pool = np.where(clean_mask & active)[0]
        bad, ok = (rng.choice(pool[y[pool] == v], ROUNDS, replace=False) for v in (1, 0))
        return [[int(i) for i in rng.permutation(pair)] for pair in zip(bad, ok)]

    g = ui.play(level)
    if "pairs" not in g:
        g.update(pairs=deal(), you=[], ai=[], show=False)

    def guess(i: int):
        pair = g["pairs"][len(g["you"])]
        g["you"].append(bool(y[i] == 1))
        g["ai"].append(bool(y[pair[int(np.argmax(pe[pair]))]] == 1))
        g["show"] = True

    done = len(g["you"]) - g["show"]                      # after a guess, stay on that pair until "Next"
    you, ai = sum(g["you"]), sum(g["ai"])
    ui.dots(["🟢" if ok else "🔴" for ok in g["you"]], ROUNDS)
    ui.draw(f'<div class="verdict">🧑 {you} : {ai} 🤖</div>')
    pair = g["pairs"][min(done, ROUNDS - 1)]
    if not g["show"]:
        ui.say("Tall bars: the card is nearly full." if done == 0 else "Look at the bars and the coins.", "think", "Tap who will stop paying")
    else:
        ai_was = "The computer got it too." if g["ai"][-1] and g["you"][-1] else "The computer got it." if g["ai"][-1] else "The computer missed it!" if g["you"][-1] else "The computer missed it too."
        ui.say(f'{"Yes, you got it!" if g["you"][-1] else "Not this time."} {ai_was}', "cheer" if g["you"][-1] else "oops", "Tap Next pair")
    for name, i, c in zip(("🅰️", "🅱️"), pair, (st.container() if g["show"] else ui.act()).columns(2)):
        r = t.iloc[i]
        with c:
            ui.customer(name, [r[b] / max(r["LIMIT_BAL"], 1) for b in ("BILL_AMT6", "BILL_AMT5", "BILL_AMT4")], r["EW_PAY_RATIO"])
            label = f"{name} stops paying" if not g["show"] else "💥 Stopped paying" if y[i] == 1 else "😀 Kept paying"
            st.button(label, key=f"guess_{name}", width="stretch", disabled=g["show"], on_click=guess, args=(i,))
    if g["show"]:
        if len(g["you"]) < ROUNDS:
            ui.act().button("Next pair ▶", type="primary", width="stretch", on_click=g.update, kwargs=dict(show=False))
        else:
            stars = 3 if you >= ai else 2 if you == ai - 1 else 1
            ui.win(level, stars, "You beat the computer!" if you > ai else "A draw with the computer!" if you == ai else "The computer wins this time. Even it gets many wrong.")
    with st.expander("🔬 The computer's real watchlist"):
        share = st.slider("How many customers can the bank call?", 0.02, 0.30, 0.10, 0.01, format="percent")
        m = ew.watchlist_metrics(y[clean_mask], pe[clean_mask], share)
        st.write(f"The **{m['watchlist_size']}** riskiest customers who look fine today. **{m['precision']:.0%}** of them stop paying, "
                 f"against {m['base_rate']:.0%} of everyone who looks fine. That is {m['lift']:.1f} times better than calling at random.")
        sub = t[clean_mask].assign(risk=pe[clean_mask]).sort_values("risk", ascending=False).head(min(m["watchlist_size"], 200))
        st.dataframe(pd.DataFrame({
            "risk": sub["risk"].to_numpy(),
            "bills, Apr to Jun": sub[["BILL_AMT6", "BILL_AMT5", "BILL_AMT4"]].to_numpy().tolist(),
            "stopped paying": np.where(sub[TARGET] == 1, "yes", "no"),
        }), hide_index=True, column_config={
            "risk": st.column_config.ProgressColumn(min_value=0.0, max_value=1.0, format="percent"),
            "bills, Apr to Jun": st.column_config.LineChartColumn()})

# =====================================================================
elif level == "thinfile":
    ui.level_top(level, "Millions of people have never had a loan, so banks know nothing about them. Their UPI habits can speak for them. "
                        "The people in this level are made up by code.")
    HABITS = {                                      # feature: (label, without the habit, with it)
        "bill_on_time_rate": ("🧾 Bills on time", 0.4, 0.95),
        "inflow_regularity": ("📆 Steady income", 0.3, 0.9),
        "bounce_count": ("🔁 No failed autopays", 3, 0),
        "low_balance_days": ("🐷 Money left over", 14, 2),
        "spend_to_inflow": ("🛍️ Spends less than earns", 1.1, 0.7),
        "months_active": ("📱 Years on UPI", 6, 36),
    }
    tf = load_thin_file()
    budget = thin_file.approvals_at_risk_budget(tf["test"]["default"], tf["p"], 0.10)
    cutoff = float(np.sort(tf["p"])[budget["approved"] - 1])
    g = ui.play(level, habits=[])

    def switch(h: str):
        # not a one-line "a if b else c": Streamlit would print its value on the page
        if h in g["habits"]:
            g["habits"].remove(h)
        else:
            g["habits"].append(h)

    person = tf["upi"][thin_file.THIN_FEATURES].median()
    for f, (_, without, with_it) in HABITS.items():
        person[f] = with_it if f in g["habits"] else without
    risk = float(tf["model"].predict_proba(pd.DataFrame([person]))[0, 1])
    ok = risk <= cutoff
    n = len(g["habits"])
    start = person.copy()
    for f, (_, without, _) in HABITS.items():
        start[f] = without
    if n == 0:
        ui.say("Push the face past the gate!", "talk", "Tap 2 good habits")
    elif n < 3:
        ui.say("Look, it moved! Some habits count more.", "hello", "Tap another habit")
    else:
        ui.say("Psst! 🐷 Money left over is a strong one.", "think", "Try with just 2")
    ui.risk_road(risk, cutoff, was=float(tf["model"].predict_proba(pd.DataFrame([start]))[0, 1]))
    keys = list(HABITS)
    choices = st.container() if ok else ui.act()
    for i in range(0, len(keys), 2):
        for f, c in zip(keys[i:i + 2], choices.columns(2)):
            c.button(HABITS[f][0], key=f"habit_{f}", width="stretch", type="primary" if f in g["habits"] else "secondary",
                     on_click=switch, args=(f,))
    if ok:
        ui.win(level, 3 if n <= 2 else 2 if n == 3 else 1,
               "Two habits were enough!" if n <= 2 else f"Yes with {n} habits! Tap some off: can you do it with 2?")
    ui.draw('<p class="center small">🧪 Made-up people. The method is real.</p>')
    with st.expander("🔬 What the score listens to"):
        ui.signed_bars(pd.Series(tf["model"][-1].coef_[0], index=thin_file.THIN_FEATURES), "more = riskier", "more = safer")
        st.write(f"In this synthetic data, {budget['approval_rate']:.0%} of people with no history could get a yes, "
                 f"with {budget['default_rate_of_approved']:.0%} of them not paying back.")

# =====================================================================
elif level == "ethics":
    ui.level_top(level, "Read the card, then tap. Every answer is something this project really checks.")
    CARDS = [                                       # (statement, is it OK?, what this project does, picture)
        ("The computer looks at your gender before it decides.", False, "Ours never sees it.", "🖥️👀🚻"),
        ("The bank says no, but won't tell you why.", False, "Here every no comes with reasons.", "🏦🤐❌"),
        ("You can ask a real person to check the computer's no.", True, "Every letter offers this.", "🙋🤝🧑‍💼"),
        ("You pay late, and the computer likes you more.", False, "We blocked this. Paying later never helps your score.", "⏰💸📈"),
        ("The computer can't see your age, so nobody checks if it is fair by age.", False,
         "Always check! Ours still says yes less often to under-25s.", "🖥️🙈🎂"),
        ("Made-up data is clearly marked as made up.", True, "Like the people in Level 5.", "🧪🏷️🧍"),
    ]
    g = ui.play(level, right=[], show=False)

    def answer(said_ok: bool):
        g["right"].append(said_ok == CARDS[len(g["right"])][1])
        g["show"] = True

    now = len(g["right"]) - g["show"]
    ui.dots(["🟢" if r else "🔴" for r in g["right"]], len(CARDS))
    text, is_ok, truth, picture = CARDS[now]
    stamp = "" if not g["show"] else "good" if g["right"][-1] else "bad"
    ui.card(f'<div class="scenecard">{picture}</div>{text}', f"big {stamp}")
    if not g["show"]:
        ui.say("Imagine this happens to you.", "think", "OK or not OK? Tap one")
        a, b = ui.act().columns(2)
        a.button("👍 OK", key="ok", width="stretch", on_click=answer, args=(True,))
        b.button("👎 Not OK", key="not_ok", width="stretch", on_click=answer, args=(False,))
    else:
        right = g["right"][-1]
        ui.say(f'{"Right!" if right else "Oops!"} It is {"OK" if is_ok else "not OK"}. {truth}', "cheer" if right else "oops", "Tap Next")
        if len(g["right"]) < len(CARDS):
            ui.act().button("Next ▶", type="primary", width="stretch", on_click=g.update, kwargs=dict(show=False))
        else:
            ui.card(f'{"🎉 Right!" if right else "😅 Oops!"} It is <b>{"OK" if is_ok else "not OK"}</b>. {truth}', "good" if right else "bad")
            n = sum(g["right"])
            ui.win(level, 3 if n == len(CARDS) else 2 if n >= 4 else 1, f"{n} of {len(CARDS)} right. A clever computer still needs rules.")
    with st.expander("🔬 Run the real checks"):
        if st.button("Run all 12 checks", width="stretch") or st.session_state.get("checked"):
            st.session_state.checked = True
            checks, proxy = ethics_results()
            passed = sum(c[0] == "✅" for c in checks)
            st.progress(passed / len(checks), text=f"{passed} of {len(checks)} pass. The others are flagged and explained.")
            for icon, title, body in checks:
                with st.popover(f"{icon} {title}", width="stretch"):
                    st.write(body)
            st.dataframe(proxy.style.format({"proxy_auc": "{:.3f}"}))
            sc = models.evaluate(core["test"][TARGET], core["p"])
            st.caption(f"Model: LightGBM, 25 features. ROC-AUC {sc['ROC-AUC']:.3f}, KS {sc['KS']:.3f}, Brier {sc['Brier']:.3f} on "
                       f"7,500 test customers. Cut-off {core['threshold']:.2f}. Full write-up: ETHICS.md and MODEL_CARD.md in the repo.")

# =====================================================================
elif level == "vault":
    ui.level_top(level, "You work at Lender A and want Lender B's customer list. Each break-in is really carried out on locked files. "
                        "The customers are samples of public data, and the lenders are made up.")
    if "vaults" not in st.session_state:
        with st.spinner("Locking the vaults..."):
            folder = tempfile.TemporaryDirectory(prefix="credit-quest-")     # removed when the session ends
            store, keys = vault_demo.set_up(Path(folder.name), core["train"])
            st.session_state.vaults = dict(folder=folder, store=store, keys=keys, models={})
    v = st.session_state.vaults
    names = vault_demo.LENDERS
    me, victim = "lender-a", "lender-b"
    BREAK_INS = [("🗝️ Use my own key", "Wrong key. They saw you try!"), ("📂 Steal the file", "You got it, but it's scrambled."),
                 ("✏️ Change their data", "Spotted! The file was refused."), ("🧽 Wipe my tracks", "The broken seal gave you away.")]
    g = ui.play(level, results={})

    def attack(title: str, run):
        g["results"][title] = run(v["store"], v["keys"], me, victim)[0]

    held = sum(g["results"].values())
    left = len(BREAK_INS) - len(g["results"])
    ui.say("It's only practice data." if not g["results"] else f"Blocked! {left} to go.", "hello" if not g["results"] else "cheer",
           "Tap a way to break in" if not g["results"] else "Tap another way")
    ui.vault("alarm" if g["results"] else "locked")
    ui.draw(f'<div class="verdict">🥷 {len(g["results"]) - held} : {held} 🛡️</div>')
    box = ui.act()
    grid = [*box.columns(2), *box.columns(2)]
    for (title, caught), run, c in zip(BREAK_INS, vault_demo.ATTACKS.values(), grid):
        with c:
            blocked = g["results"].get(title)
            st.button(title, key=f"attack_{run.__name__}", width="stretch", disabled=blocked is not None, on_click=attack, args=(title, run))
            if blocked is not None:
                ui.card(f"🛡️ <b>Blocked!</b> {caught}" if blocked else "⚠️ <b>You got in!</b>", "good" if blocked else "bad")
    if held == len(BREAK_INS):
        ui.win(level, 3, "Every lender has its own lock, so nobody can peek at the others.")
    with st.expander("🔬 Look inside the vaults"):
        mine, theirs = v["store"].open(me, v["keys"][me]), v["store"].open(victim, v["keys"][victim])
        see, own, log_tab = st.tabs(["👀 What you see", "🧠 Your own model", "📜 Security log"])
        with see:
            st.write("Your file, opened with your key:")
            st.dataframe(mine.get_table("customers")[["LIMIT_BAL", "PAY_0", "BILL_AMT1", "PAY_AMT1"]].head(4), hide_index=True)
            st.write("Their file, stolen:")
            st.code(theirs.path("customers").read_bytes()[:96].hex(" ", 2), language=None, wrap_lines=True)
        with own:
            org = st.segmented_control("Lender", list(names), format_func=names.get, default=me, label_visibility="collapsed") or me
            if st.button(f"Train {names[org]}'s model on its own customers", width="stretch"):
                with st.spinner("Training..."):
                    booster = vault_demo.train_own_model(v["store"].open(org, v["keys"][org]))
                    v["models"][org] = models.evaluate(core["test"][TARGET], booster.predict(core["test"][FEATURES]))["ROC-AUC"]
            for (o, auc), c in zip(v["models"].items(), st.columns(len(names))):
                c.metric(names[o], f"{auc:.3f}", help="ROC-AUC on 7,500 customers no lender trained on. 0.5 is guessing, 1 is perfect.")
        with log_tab:
            st.write("Lender B's log. The seal is unbroken." if theirs.audit.is_intact() else "⚠️ Lender B's log has been edited.")
            log = pd.DataFrame(theirs.audit.entries())[["time", "action", "allowed"]].iloc[::-1]
            log["allowed"] = log["allowed"].map({True: "yes", False: "refused"})
            st.dataframe(log.head(10), hide_index=True)
        st.caption("How it works, and what it does not protect yet: SECURITY.md in the repo.")

# =====================================================================
if level == "home" or level in ui.PANELS:
    saving.box()
if level in ("home", "signin") or level in ui.PANELS:
    ui.help_box()
saving.keep_up()
