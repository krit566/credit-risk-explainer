"""Play Credit Quest the way a visitor does: tap through every level to a win."""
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


def stars(at, level):
    return at.session_state["stars"].get(level)


def test_home_leads_to_the_first_level_and_back(start):
    at = start()
    next(b for b in at.button if "Play" in b.label).click().run()
    assert at.session_state["page"] == "selfcheck"
    tap(at, "home")
    assert at.session_state["page"] == "home"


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
    assert not stars(at, "fairness")               # the bank's own setting is unfair to the young
    at.toggle(key="per_age").set_value(True).run()
    assert stars(at, "fairness") == 3


def test_beat_the_ai(start):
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
def test_penny_explains_each_level_before_it_starts(start, level):
    at = start(level, intro=True)
    assert "penny large" in " ".join(m.value for m in at.markdown)
    tap(at, "intro_next")
    tap(at, "intro_next")
    page = " ".join(m.value for m in at.markdown)
    assert "penny large" not in page and 'class="bubble' in page
    tap(at, "explain")
    tap(at, "intro_skip")
    assert "penny large" not in " ".join(m.value for m in at.markdown)
