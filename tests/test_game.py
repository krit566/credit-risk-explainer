"""Play Credit Quest the way a visitor does: tap through every level to a win."""
import re
import sys
from pathlib import Path

import pytest

from credit_risk.data import DATA_PATH

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"
pytestmark = pytest.mark.skipif(not DATA_PATH.exists(), reason="needs data/credit.csv")


LEVELS = ("selfcheck", "detective", "fairness", "radar", "thinfile", "ethics", "vault")


def tap(at, key):
    at.button(key=key).click().run()
    assert not at.exception, at.exception
    assert not [m for m in at.markdown if "None" in m.value], "a stray value was printed on the page"


def keys(at, start):
    return [b.key for b in at.button if b.key and b.key.startswith(start) and not b.disabled]


@pytest.fixture(scope="module")
def start():
    def new(level="home", intro=False):
        at = AppTest.from_file(str(APP), default_timeout=120)
        at.session_state["page"] = level
        at.session_state["intro"] = {} if intro else dict.fromkeys(LEVELS, 9)       # 9: Penny's opening lines were read
        at.run()
        assert not at.exception, at.exception
        return at
    return new


def said(at):
    return " ".join(m.value for m in at.markdown if not m.value.startswith("\n<style"))


def stars(at, level):
    return at.session_state["stars"].get(level)


def test_home_leads_to_the_first_level_and_back(start):
    at = start()
    tap(at, "door_game")
    tap(at, "play_next")
    assert at.session_state["page"] == "selfcheck"
    tap(at, "home")
    assert at.session_state["page"] == "game"


@pytest.mark.parametrize("choice", [0, -1])        # the safest answers, then the riskiest
def test_your_score(start, choice):
    at = start("selfcheck")
    for q in ("limit_", "use_", "share_", "late_"):
        tap(at, keys(at, q)[choice])
    while not stars(at, "selfcheck"):
        tap(at, keys(at, "up_")[0])
    tap(at, "next")
    assert at.session_state["page"] == "detective"


def test_every_case_can_be_flipped(start):
    at = start("detective")
    for _ in range(8):
        moves = keys(at, "move_")
        assert len(moves) == 4
        for a, b in [(a, b) for i, a in enumerate(moves) for b in moves[i + 1:]]:
            tap(at, a)
            tap(at, b)
            if "again" in [x.key for x in at.button]:
                break
        assert "again" in [x.key for x in at.button]
        next(b for b in at.button if "Another customer" in b.label).click().run()
    assert stars(at, "detective")


def test_be_fair(start):
    at = start("fairness")
    crowd = at.session_state["play"]["fairness"]["crowd"]
    wrong = {young: sum(y == young and w for y, w in crowd) for young in (True, False)}
    assert wrong[True] > wrong[False] > 0          # good payers under 25 hear a wrong no more often
    while keys(at, "face_"):
        tap(at, keys(at, "face_")[0])
    for key in ("fix_hide", "fix_all"):
        tap(at, key)
        assert not stars(at, "fairness")
    tap(at, "fix_same")
    assert stars(at, "fairness") == 1              # three stars only for the right fix first time
    page = " ".join(m.value for m in at.markdown)
    assert page.count("3 wrong no") == 2           # the fix leaves both ages with the same number


def test_the_fair_fix_costs_the_bank_nothing_extra():
    from credit_risk import fairness, models
    from credit_risk.data import TARGET, load_clean, readable_groups, split
    test = split(load_clean())[1]
    try:
        bundle = models.load("gbm")
    except FileNotFoundError:
        pytest.skip("needs the trained model")
    p, thr, y = models.predict_proba(bundle["model"], test), bundle["threshold"], test[TARGET].to_numpy()
    young = readable_groups(test)["AGE"] == "<25"
    lines = fairness.group_thresholds(y, p, young, float((p[y == 0] >= thr).mean()))
    fixed = (p >= young.map(lines).to_numpy()).astype(float)
    assert models.expected_cost(y, fixed, 0.5) <= models.expected_cost(y, p, thr)


def test_an_update_replaces_every_old_module(start):
    """As on the host: a visit is under way, then new files arrive while old copies are still in memory."""
    at = start("connect")
    tap(at, "ask_bank-a")
    old = {n: sys.modules[n] for n in ("ui", "panels", "saving", "credit_risk.connect", "credit_risk.vault")}
    del old["credit_risk.connect"].USES, old["ui"].joining
    sys.credit_quest_versions = None
    for key in ("who_c102", "say_yes", "see", "as_bank"):
        tap(at, key)
    assert all(sys.modules[n] is not m for n, m in old.items())
    assert "help first" in said(at)


def test_players_never_read_the_word_ai():
    for name in ("streamlit_app.py", "ui.py", "panels.py", "saving.py", "signin.py"):
        assert not re.search(r"\bAI\b", (APP.parent / name).read_text(encoding="utf-8")), name


def test_beat_the_computer(start):
    at = start("radar")
    for turn in range(5):
        tap(at, keys(at, "guess_")[0])
        if turn < 4:
            next(b for b in at.button if "Next pair" in b.label).click().run()
    assert stars(at, "radar")
    assert len(at.session_state["play"]["radar"]["you"]) == 5


def test_first_loan_needs_two_habits(start):
    at = start("thinfile")
    tap(at, "habit_low_balance_days")
    assert not stars(at, "thinfile")
    tap(at, "habit_inflow_regularity")
    assert stars(at, "thinfile") == 3


def test_ok_or_not_ok(start):
    at = start("ethics")
    for i, key in enumerate(["not_ok", "not_ok", "ok", "not_ok", "not_ok", "ok"]):
        tap(at, key)
        if i < 5:
            next(b for b in at.button if b.label == "Next ▶").click().run()
    assert stars(at, "ethics") == 3
    next(b for b in at.button if "Run all" in b.label).click().run()
    assert not at.exception


def test_hack_the_bank(start):
    at = start("vault")
    for key in keys(at, "attack_"):
        tap(at, key)
    assert stars(at, "vault") == 3
    next(b for b in at.button if "Train" in b.label).click().run()
    assert not at.exception


@pytest.mark.parametrize("level", LEVELS)
def test_pictures_explain_each_level_before_it_starts(start, level):
    at = start(level, intro=True)
    assert "comic" in said(at) and "penny large" in said(at)
    tap(at, "intro_next")
    assert "penny large" not in said(at) and 'class="bubble' in said(at)
    tap(at, "explain")
    assert "penny large" in said(at)


@pytest.mark.parametrize("page", ("home", "game", "bank", "connect", "dashboard", "signin", *LEVELS))
def test_every_screen_says_the_one_thing_to_do(start, page):
    """One yellow instruction, short enough to read at a glance."""
    lines = re.findall(r'class="do"><i>👉</i> (.*?)</div>', said(start(page)))
    assert len(lines) == 1 and len(lines[0].split()) <= 9, lines
