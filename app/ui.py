"""Look and feel for Credit Quest: mauve theme, Penny the guide, stars and ranks, and the small HTML pieces of the game.

Kept apart from streamlit_app.py so the app file reads as the rules of each level.
"""
import base64
import html
from functools import cache
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

LOADED = Path(__file__).stat().st_mtime_ns      # which version of this file is running; see streamlit_app.py
MAUVE = "#8E5B8A"
MAUVE_DARK = "#5E3A5C"
MAUVE_LIGHT = "#E8D3EA"
GOOD = "#2F7D5F"
BAD = "#C0475B"

LEVELS = {                                    # key: (emoji, name)
    "selfcheck": ("📝", "Your score"),
    "detective": ("🔍", "Flip the no"),
    "fairness": ("⚖️", "Be fair"),
    "radar": ("📡", "Beat the computer"),
    "thinfile": ("🌱", "First loan"),
    "ethics": ("🛡️", "OK or not OK?"),
    "vault": ("🔐", "Hack the bank"),
}

# What Penny says before a level starts, one bubble at a time: (mood, words)
INTROS = {
    "selfcheck": [("talk", "A credit card is borrowed money. The bank watches how you pay it back."),
                  ("hello", "Tell me about a pretend card, and the bank's computer will give you a score!")],
    "detective": [("oops", "The bank said no to this person. But a no can become a yes!"),
                  ("talk", "The computer guesses each person's risk. Low risk means yes. Let's bring it down.")],
    "fairness": [("think", "A computer can be unfair without meaning to."),
                 ("talk", "It can say no to good people. Let's find them, and then fix it!")],
    "radar": [("think", "Some people look fine today, but stop paying later. Can you tell who?"),
              ("hello", "You and the computer get the same clues. Five rounds. Beat it!")],
    "thinfile": [("oops", "Never had a loan? Then the bank knows nothing about you, and often says no."),
                 ("talk", "But the way you use UPI shows your habits. Let's pick good ones!")],
    "ethics": [("think", "Clever is not the same as fair. Computers need rules."),
               ("hello", "I'll show you a card. You tell me if it's OK!")],
    "vault": [("think", "Banks hold private facts about people. Is that data safe?"),
              ("hello", "Today you're the hacker! Try to steal another bank's list.")],
}

# The words a beginner meets in each level
WORDS = {
    "selfcheck": {"Card limit": "the most you can spend on the card.",
                  "Minimum": "the small part of the bill you must pay each month."},
    "detective": {"Risk": "how likely someone is to stop paying."},
    "fairness": {"Fair": "good payers get the same chance, whatever their age."},
    "radar": {"Card used": "how much of the card limit is spent."},
    "thinfile": {"Credit history": "the record of how you paid back loans before.", "UPI": "paying from your bank account with your phone."},
    "ethics": {"The bank's rules": "what a bank promises its computer will and won't do."},
    "vault": {"Encryption": "scrambling data, so only the right key can read it."},
}
PANELS = {                                    # key: (emoji, name, what happens there)
    "bank": ("🏦", "Bank", "Lock customer files away"),
    "game": ("🎮", "Customer", "Learn by playing 7 tiny games"),
    "connect": ("🔗", "Connect", "Join a customer to a bank"),
    "dashboard": ("📊", "Dashboard", "See how that customer is doing"),
}
MONTHS = ["Apr", "May", "Jun", "Jul", "Aug", "Sep"]
MAX_STARS = 3 * len(LEVELS)
RANKS = [(0, "Trainee"), (6, "Junior analyst"), (12, "Risk analyst"), (18, "Chief risk officer")]
LENDER_REPORT_URL = "https://lender-model-report.vercel.app"


# ---------- game state ----------
def init_state():
    st.session_state.setdefault("page", "home")
    st.session_state.setdefault("stars", {})     # best stars for each finished level
    st.session_state.setdefault("play", {})      # what is happening in each level right now
    st.session_state.setdefault("intro", {})     # how many of Penny's opening lines were read, by level


def go_to(page: str):
    st.session_state.page = page
    st.session_state.new_page = True


def scroll(script: str):
    st.html(f"<script>{script}</script>", unsafe_allow_javascript=True)


def play(level: str, **start) -> dict:
    """This level's state in the current round, created the first time it is needed."""
    return st.session_state.play.setdefault(level, start)


def again(level: str):
    st.session_state.play.pop(level, None)


def total() -> int:
    return sum(st.session_state.stars.values())


def rank() -> str:
    return [name for need, name in RANKS if total() >= need][-1]


def next_level() -> str | None:
    return next((k for k in LEVELS if k not in st.session_state.stars), None)


# ---------- styling ----------
CSS = f"""
<style>
.block-container {{ padding-top: 3.6rem; padding-bottom: 5rem; max-width: 760px; }}
.stButton button {{ border-radius: 16px; min-height: 3.4rem; font-weight: 600; border-width: 2px;
                    transition: transform .12s, box-shadow .12s; }}
.stButton button:hover:not(:disabled) {{ transform: translateY(-2px); box-shadow: 0 6px 16px rgba(94,58,92,.18); }}
.stButton button:active:not(:disabled) {{ transform: scale(.97); }}
.stButton button p {{ font-size: 1.05rem; line-height: 1.25; }}
.stButton button * {{ white-space: normal !important; overflow: visible !important; }}
.st-key-hud button {{ min-height: 2.4rem; }}
.st-key-map button {{ min-height: 6.2rem; }}
.st-key-map button p {{ line-height: 1.45; }}
.stMain .st-key-crowd[data-testid="stHorizontalBlock"], .stMain .st-key-crowd [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap; gap: .5rem; }}
.st-key-crowd button {{ min-height: 3.2rem; padding: 0; }} .st-key-crowd button p {{ font-size: 1.7rem; }}
.st-key-crowd button:not(:disabled) {{ border-color: {BAD}; background: #FDF1F3; }} .st-key-crowd button:disabled {{ border-color: transparent; background: transparent; }}
.st-key-start button p {{ font-size: 1.35rem; }}
.center {{ text-align: center; }}
.hero {{ text-align: center; }}
.hero h1 {{ color: {MAUVE_DARK}; font-size: 2.6rem; padding: 0; margin: 0; }}
.hero p, .goal p {{ color: #6B5A6E; font-size: 1.15rem; margin: .2rem 0 0; }}
.goal {{ text-align: center; margin: 0; }}
.penny {{ display: flex; align-items: center; gap: .9rem; margin: .6rem 0 .7rem; }}
.penny img {{ width: 92px; height: 92px; flex: none; }}
.bubble {{ position: relative; background: white; border: 2px solid {MAUVE}; border-radius: 18px; padding: .7rem 1rem;
           font-size: 1.08rem; font-weight: 600; line-height: 1.35; color: {MAUVE_DARK}; }}
.bubble::before {{ content: ""; position: absolute; left: -9px; top: calc(50% - 8px); width: 14px; height: 14px; background: white;
                   border: solid {MAUVE}; border-width: 0 0 2px 2px; transform: rotate(45deg); }}
.penny.large {{ flex-direction: column-reverse; gap: 1.1rem; margin: 1rem 0; }}
.penny.large img {{ width: 190px; height: 190px; }}
.penny.large .bubble {{ font-size: 1.3rem; text-align: center; padding: 1rem 1.3rem; }}
.penny.large .bubble::before {{ left: calc(50% - 8px); top: auto; bottom: -9px; border-width: 0 2px 2px 0; }}
.say0 {{ animation: say0 .35s ease-out; }} .say1 {{ animation: say1 .35s ease-out; }}
@keyframes say0 {{ from {{ transform: scale(.85); opacity: 0; }} }} @keyframes say1 {{ from {{ transform: scale(.85); opacity: 0; }} }}
.word {{ background: #FFF6DA; border-radius: 14px; padding: .6rem 1rem; margin: .4rem 0; text-align: center; color: {MAUVE_DARK}; }}
.win img {{ width: 120px; height: 120px; }}
.goal h2 {{ color: {MAUVE_DARK}; padding: 0; margin: 0; font-size: 1.8rem; }}
.hudtext {{ text-align: center; font-weight: 700; color: {MAUVE_DARK}; }}
/* keep pairs side by side on phones, so a whole round fits on the screen */
.stMain [data-testid="stHorizontalBlock"] {{ flex-wrap: nowrap; gap: .6rem; }}
.stMain [data-testid="stColumn"] {{ min-width: 0; }}
.st-key-hud {{ align-items: center; }}
.stMain .st-key-map {{ flex-wrap: wrap; }}
.stMain .st-key-map[data-testid="stHorizontalBlock"], .stMain .st-key-map [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap; gap: 1rem; }}
.card {{ background: white; border: 2px solid {MAUVE_LIGHT}; border-radius: 18px; padding: .9rem 1.1rem; margin-bottom: .5rem; }}
.card.good {{ border-color: {GOOD}; background: #F1FAF5; }}
.card.bad {{ border-color: {BAD}; background: #FDF1F3; }}
.card.big {{ text-align: center; font-size: 1.35rem; font-weight: 600; padding: 1.6rem 1.1rem; color: {MAUVE_DARK}; }}
.win {{ text-align: center; background: linear-gradient(135deg, {MAUVE_DARK}, {MAUVE}); color: white; border-radius: 22px;
        padding: 1.1rem; margin: .6rem 0; animation: pop .45s ease-out; }}
.win .stars {{ font-size: 2.6rem; line-height: 1.2; }}
.win p {{ margin: .2rem 0 0; font-size: 1.1rem; }}
.off {{ filter: grayscale(1); opacity: .35; }}
.dots {{ text-align: center; letter-spacing: .4rem; margin: .2rem 0 .6rem; }}
.verdict {{ text-align: center; font-size: 1.7rem; font-weight: 800; }}
.verdict.good {{ color: {GOOD}; }} .verdict.bad {{ color: {BAD}; }}
.meter {{ position: relative; height: 22px; border-radius: 999px; margin: 1.9rem 0 .3rem;
         background: linear-gradient(90deg, {GOOD} 0%, #E7C46A 45%, {BAD} 100%); }}
.meter .mark {{ position: absolute; top: -26px; transform: translateX(-50%); font-size: 1.5rem; line-height: 1; transition: left .8s ease; }}
.meter .cut {{ position: absolute; top: -4px; width: 4px; height: 30px; background: {MAUVE_DARK}; border-radius: 2px; }}
.ends {{ display: flex; justify-content: space-between; color: #6B5A6E; font-size: .9rem; }}
.dial {{ position: relative; width: 240px; height: 120px; margin: .4rem auto 0; overflow: hidden; }}
.dial .arc {{ position: absolute; width: 240px; height: 240px; border-radius: 50%;
             background: conic-gradient(from 270deg, {BAD} 0deg, #E7C46A 95deg, {GOOD} 180deg, transparent 180deg); }}
.dial .hole {{ position: absolute; left: 34px; top: 34px; width: 172px; height: 172px; border-radius: 50%; background: #FBF7FC; }}
.dial .needle {{ position: absolute; left: 118px; bottom: 0; width: 5px; height: 100px; border-radius: 3px; background: {MAUVE_DARK};
                transform-origin: 50% 100%; transition: transform 1s cubic-bezier(.3,1.5,.5,1); }}
.score {{ text-align: center; font-size: 3rem; font-weight: 800; color: {MAUVE_DARK}; line-height: 1.1; }}
.chips {{ display: flex; flex-wrap: wrap; gap: .4rem; justify-content: center; margin: .5rem 0; }}
.chip {{ border-radius: 999px; padding: .3rem .8rem; font-weight: 600; font-size: .95rem; }}
.chip.up {{ background: #FBE3E7; color: #8E2B3D; }} .chip.down {{ background: #DDF1E7; color: #1F5E46; }}
.ages {{ display: grid; grid-template-columns: 1fr 1fr; gap: .6rem; margin: .6rem 0; }}
.ages .card {{ text-align: center; margin: 0; }} .ages .faces {{ font-size: 1.5rem; line-height: 1.4; min-height: 2.1rem; }}
.months {{ display: flex; gap: .7rem; align-items: flex-end; height: 110px; justify-content: center; margin: .5rem 0; }}
.months div {{ width: 44px; background: {MAUVE_LIGHT}; border-radius: 8px; height: 90px; position: relative; }}
.months div b {{ position: absolute; bottom: 0; left: 0; right: 0; background: {MAUVE}; border-radius: 8px; }}
.months div span {{ position: absolute; bottom: -20px; width: 100%; text-align: center; font-size: .8rem; color: #6B5A6E; }}
.months.six {{ height: 130px; gap: .5rem; padding-bottom: 20px; margin-top: 1.6rem; }}
.months.six div {{ flex: 1; max-width: 60px; min-width: 0; height: 100px; }}
.months.six em {{ position: absolute; top: -26px; width: 100%; text-align: center; font-style: normal; }}
.months.six u {{ position: absolute; bottom: 4px; width: 100%; text-align: center; text-decoration: none; color: white; font-size: .78rem; font-weight: 700; }}
.files {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: .6rem; margin: .4rem 0; }}
.files .card {{ text-align: center; margin: 0; }} .face {{ font-size: 2.4rem; line-height: 1.3; }}
.code {{ font-family: monospace; }}
.step {{ text-align: center; font-weight: 700; color: {MAUVE_DARK}; margin: .6rem 0 .2rem; }}
.phone {{ max-width: 320px; margin: .4rem auto .9rem; background: white; border: 6px solid {MAUVE_DARK}; border-radius: 28px;
          padding: 1rem 1.2rem; text-align: center; color: {MAUVE_DARK}; animation: pop .45s ease-out; }}
.phone p {{ margin: .5rem 0 .2rem; }} .phone ul {{ list-style: none; padding: 0; margin: 0; font-weight: 600; }} .phone li {{ margin: .2rem 0; }}
.joined {{ display: flex; align-items: center; justify-content: center; gap: .6rem; font-size: 2.6rem; margin: 1.4rem 0; animation: pop .45s ease-out; }}
.joined span {{ display: flex; flex-direction: column; align-items: center; line-height: 1.2; }} .joined small {{ font-size: 1rem; font-weight: 700; color: {MAUVE_DARK}; }}
.joined i {{ flex: 1; max-width: 90px; height: 4px; border-radius: 2px; background: {MAUVE}; }}
.st-key-nav button {{ min-height: 3.6rem; padding: .3rem .1rem; }} .st-key-nav button p {{ font-size: .88rem; }}
.small {{ color: #6B5A6E; font-size: .9rem; }}
@keyframes pop {{ 0% {{ transform: scale(.8); opacity: 0; }} 70% {{ transform: scale(1.04); }} 100% {{ transform: scale(1); opacity: 1; }} }}
@media (prefers-reduced-motion: reduce) {{ * {{ animation: none !important; transition: none !important; }} }}
</style>
"""


def draw(markup: str):
    st.markdown(markup, unsafe_allow_html=True)


def star_row(n: int) -> str:
    return "⭐" * n + f'<span class="off">{"⭐" * (3 - n)}</span>'


# ---------- screens every level shares ----------
def draw_hud(level: str):
    st.session_state.hud.markdown(f'<div class="hudtext">Level {list(LEVELS).index(level) + 1} of {len(LEVELS)} · ⭐ {total()}</div>',
                                  unsafe_allow_html=True)


@cache
def penny(mood: str) -> str:
    """Penny as an image tag. Her pictures are shared with the lender report; scripts/make_mascot.py draws them."""
    svg = Path(__file__).resolve().parents[1] / "web" / "public" / "penny" / f"{mood}.svg"
    return f'<img alt="" src="data:image/svg+xml;base64,{base64.b64encode(svg.read_bytes()).decode()}">'


def bubble(text: str, mood: str, size: str = "") -> str:
    # The class changes with the words, so the bubble pops again each time she says something new
    pop = st.session_state.setdefault("pop", {"text": text, "n": 0})
    if pop["text"] != text:
        pop.update(text=text, n=1 - pop["n"])
    return f'<div class="penny {size}">{penny(mood)}<div class="bubble say{pop["n"]}" role="status">{html.escape(text)}</div></div>'


def say(text: str, mood: str = "talk"):
    """Penny's advice for this moment, at the top of the level."""
    st.session_state.guide.markdown(bubble(text, mood), unsafe_allow_html=True)


def words(level: str):
    for word, meaning in WORDS[level].items():
        draw(f'<div class="word">📖 <b>{word}</b>: {meaning}</div>')


def level_top(level: str, help_text: str):
    """Home button, stars and help on one line, then Penny. The first time, she explains the level before it starts."""
    emoji, name = LEVELS[level]
    seen, lines = st.session_state.intro, INTROS[level]
    step = seen.get(level, 0)
    with st.container(key="hud", horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
        st.button("🏠", key="home", help="Back to the map", on_click=go_to, args=("game",))
        st.session_state.hud = st.empty()
        draw_hud(level)
        with st.popover("❓", help="Ask Penny"):
            words(level)
            st.write(help_text)
            st.button("🐷 Explain it again", key="explain", on_click=seen.pop, args=(level, None))
    draw(f'<div class="goal"><h2>{emoji} {html.escape(name)}</h2></div>')
    if step >= len(lines):
        st.session_state.guide = st.empty()
        return
    mood, text = lines[step]
    draw(bubble(text, mood, "large"))
    last = step == len(lines) - 1
    if last:
        words(level)
    st.button("Let's play ▶" if last else "Next ▶", key="intro_next", type="primary", width="stretch",
              on_click=seen.__setitem__, args=(level, step + 1))
    if not last:
        st.button("Skip", key="intro_skip", type="tertiary", width="stretch", on_click=seen.__setitem__, args=(level, len(lines)))
    st.stop()


def win(level: str, stars: int, lesson: str):
    """Keep the best result, let Penny say what the level taught, and lead on to the next one."""
    st.session_state.guide.empty()                     # she has moved down to the result
    best = st.session_state.stars.get(level, 0)
    if stars > best:
        st.session_state.stars[level] = stars
        draw_hud(level)                                # the count above was drawn before this win
        st.balloons()
        scroll("setTimeout(() => document.querySelector('.win')?.scrollIntoView({behavior: 'smooth', block: 'center'}), 300)")
    draw(f'<div class="win">{penny("cheer" if stars > 1 else "talk")}<div class="stars">{star_row(stars)}</div><p>{html.escape(lesson)}</p></div>')
    a, b = st.columns(2)
    a.button("🔁 Play again", key="again", width="stretch", on_click=again, args=(level,))
    keys = list(LEVELS)
    following = keys[keys.index(level) + 1] if level != keys[-1] else "game"
    b.button("🏆 Finish" if following == "game" else "Next level ▶", key="next", type="primary", width="stretch",
             on_click=go_to, args=(following,))


def panel_top(panel: str, help_text: str):
    """The four panels in one row, then this panel's name and room for Penny."""
    with st.container(key="nav"):
        for (key, (emoji, name, _)), c in zip(PANELS.items(), st.columns(len(PANELS))):
            c.button(f"{emoji}  \n{name}", key=f"nav_{key}", width="stretch", type="primary" if key == panel else "secondary",
                     on_click=go_to, args=(key,))
    if panel != "game":
        st.session_state.guide = st.empty()
        with st.popover("❓ What is this?", type="tertiary"):
            st.write(help_text)


def home():
    draw('<div class="hero"><h1>Credit Quest</h1></div>')
    draw(bubble("Hi, I'm Penny! Here banks and customers meet. New to this? Start with the game.", "hello", "large"))
    with st.container(key="start"):
        st.button("🎮 Play the game", type="primary", width="stretch", on_click=go_to, args=("game",))
    with st.container(key="doors"):
        for key in ("bank", "connect", "dashboard"):
            emoji, name, what = PANELS[key]
            st.button(f"{emoji} **{name}**  \n{what}", key=f"door_{key}", width="stretch", on_click=go_to, args=(key,))
    draw('<p class="center small">A student project for learning. The people are made up. Not real lending advice.</p>')


def game():
    upcoming, started = next_level(), bool(st.session_state.stars)
    panel_top("game", "")
    if upcoming is None:
        draw(bubble("You did it! Now you know how a bank's computer thinks.", "cheer", "large"))
        draw(f'<div class="hero"><p>🏆 {rank()} · ⭐ {total()} of {MAX_STARS}</p></div>')
        if total() < MAX_STARS:
            draw('<p class="center small">Replay a level to win its missing stars.</p>')
    else:
        draw(bubble(f"Welcome back! Next stop: {LEVELS[upcoming][1]}" if started else
                    "Banks use computers to decide who gets a loan. I'll show you how, in 7 tiny games.", "hello", "large"))
        if started:
            draw(f'<div class="hero"><p>{rank()} · ⭐ {total()} of {MAX_STARS}</p></div>')
        with st.container(key="start"):
            st.button("▶ Keep playing" if started else "▶ Play with Penny", type="primary", width="stretch",
                      on_click=go_to, args=(upcoming,))
    with st.container(key="map", horizontal=True, horizontal_alignment="center"):
        for i, (key, (emoji, name)) in enumerate(LEVELS.items(), 1):
            won = st.session_state.stars.get(key)
            st.button(f"{emoji}  \n{i}. {name}  \n{'⭐' * won if won else '· · ·'}", key=f"map_{key}", width=155,
                      on_click=go_to, args=(key,))
    draw('<p class="center small">A student project for learning. Not real lending advice.</p>')


# ---------- game pieces ----------
def card(body: str, kind: str = ""):
    draw(f'<div class="card {kind}">{body}</div>')


def dots(done: list[str], length: int):
    """Progress through a round: one mark for each turn."""
    draw(f'<div class="dots">{"".join(done)}{"⚪" * (length - len(done))}</div>')


def verdict(yes: bool, text: str = ""):
    draw(f'<div class="verdict {"good" if yes else "bad"}">{"✅ YES" if yes else "❌ NO"}{" · " + html.escape(text) if text else ""}</div>')


def risk_meter(p: float, cutoff: float):
    """Green (safe) to red (risky), with the bank's line. Left of the line is a yes."""
    at = lambda v: min(max(v, 0.02), 0.98) * 100  # noqa: E731
    draw(f'<div class="meter" role="img" aria-label="Risk {p:.0%}. The bank says yes below {cutoff:.0%}.">'
         f'<div class="cut" style="left:{at(cutoff)}%"></div><div class="mark" style="left:{at(p)}%">{"😀" if p < cutoff else "😟"}</div></div>'
         f'<div class="ends"><span>🙂 yes, left of the line</span><span>risky</span></div>')


def score_dial(score: int):
    turn = (score - 300) / 600 * 180 - 90
    draw(f'<div class="dial"><div class="arc"></div><div class="hole"></div><div class="needle" style="transform:rotate({turn:.0f}deg)"></div></div>'
         f'<div class="score">{score}</div><div class="center small">out of 900 · a toy score, not CIBIL</div>')


def pushes(groups: pd.Series):
    """What the model noticed, as chips: more arrows, bigger push. `groups` holds summed SHAP values."""
    chips = []
    for name, v in groups.reindex(groups.abs().sort_values(ascending=False).index).items():
        size = sum(abs(v) >= limit for limit in (0.05, 0.4, 1.0))
        if size:
            chips.append(f'<span class="chip {"up" if v > 0 else "down"}">{name} {("👎" if v > 0 else "👍") * size}</span>')
    draw(f'<div class="chips">{"".join(chips)}</div>')


def ages(faces: dict[bool, str], what: str):
    """Two boxes, under 25 and older, with one face for each person counted so far."""
    draw('<div class="ages">' + "".join(
        f'<div class="card"><b>{name}</b><div class="faces">{faces[young] or "&nbsp;"}</div>'
        f'<span class="small">{len(faces[young])} {html.escape(what)}</span></div>'
        for young, name in ((True, "Under 25"), (False, "25 or older"))) + "</div>")


def customer(name: str, used: list[float], paid: float):
    """Three bars showing how full the card was each month, and how much of the bill gets paid."""
    bars = "".join(f'<div><b style="height:{min(max(u, 0.02), 1):.0%}"></b><span>{m}</span></div>'
                   for m, u in zip(("Apr", "May", "Jun"), used))
    card(f'<div class="center"><b>{name}</b><div class="small">💳 card used</div><div class="months">{bars}</div><br>'
         f'🪙 pays back <b>{paid:.0%}</b></div>')


def six_months(used: list[float], late: list[int]):
    """How full the card was each month, with an alarm clock on the months that were paid late."""
    draw('<div class="card"><div class="center small">💳 How full the card was · ⏰ paid late</div><div class="months six">' + "".join(
        f'<div class="{"late" if n else ""}"><em>{"⏰" if n else ""}</em><b style="height:{min(max(u, 0.02), 1):.0%}"></b>'
        f'<u>{u:.0%}</u><span>{m}</span></div>' for m, u, n in zip(MONTHS, used, late)) + "</div></div>")


def signed_bars(values: pd.Series, up_label: str = "pushes risk up", down_label: str = "pulls risk down"):
    """Horizontal bars sorted by size: red for risk-raising values, green for risk-lowering ones."""
    d = pd.DataFrame({"feature": values.index, "value": values.to_numpy()})
    d["effect"] = d["value"].map(lambda v: up_label if v > 0 else down_label)
    chart = alt.Chart(d).mark_bar(cornerRadius=4).encode(
        x=alt.X("value:Q", title=None),
        y=alt.Y("feature:N", sort=alt.EncodingSortField("value", order="descending"), title=None),
        color=alt.Color("effect:N", scale=alt.Scale(domain=[up_label, down_label], range=[BAD, GOOD]),
                        legend=alt.Legend(orient="bottom", title=None)),
        tooltip=["feature", alt.Tooltip("value:Q", format=".3f")],
    ).properties(height=max(160, 28 * len(d)))
    st.altair_chart(chart, width="stretch")
