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

# How each level opens: Penny's mood, the goal in one line, and three pictures that tell the story
INTROS = {
    "selfcheck": ("hello", "Let's find your credit score!", [("💳", "You borrow"), ("📅", "You pay back"), ("🎯", "You get a score")]),
    "detective": ("oops", "Turn this no into a yes!", [("🙋", "Someone asks"), ("❌", "Bank says no"), ("🛠️", "You fix it")]),
    "fairness": ("think", "Find who was treated unfairly!", [("😀", "They paid back"), ("🚫", "Still heard no"), ("⚖️", "Make it fair")]),
    "radar": ("hello", "Spot trouble before the computer does!", [("😀😀", "Both look fine"), ("💥", "One stops paying"), ("🕵️", "Guess who")]),
    "thinfile": ("oops", "Help someone get a first loan!", [("🌱", "Never had a loan"), ("📱", "Has UPI habits"), ("🤝", "Gets a yes")]),
    "ethics": ("think", "You be the judge!", [("🃏", "See a card"), ("👍👎", "OK or not?"), ("⭐", "Win stars")]),
    "vault": ("hello", "Be the thief. Try to break in!", [("🥷", "You sneak in"), ("🔐", "Data is locked"), ("🚨", "Will it hold?")]),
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
    "bank": ("🏦", "Bank", "Lock files away"),
    "game": ("🎮", "Customer", "Play 7 tiny games"),
    "connect": ("🔗", "Connect", "Join the two"),
    "dashboard": ("📊", "Dashboard", "See the result"),
}
JOURNEY = ["game", "bank", "connect", "dashboard"]      # the order a beginner should visit them
MONTHS = ["Apr", "May", "Jun", "Jul", "Aug", "Sep"]
MAX_STARS = 3 * len(LEVELS)
RANKS = [(0, "Trainee"), (6, "Junior analyst"), (12, "Risk analyst"), (18, "Chief risk officer")]
LENDER_REPORT_URL = "https://lender-model-report.vercel.app"


# ---------- game state ----------
def init_state():
    st.session_state.setdefault("page", "home")
    st.session_state.setdefault("stars", {})     # best stars for each finished level
    st.session_state.setdefault("play", {})      # what is happening in each level right now
    st.session_state.setdefault("intro", {})     # levels whose opening was seen
    st.session_state.setdefault("visited", [])   # panels the visitor has finished once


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
.st-key-nav button {{ min-height: 3.6rem; padding: .3rem .1rem; }} .st-key-nav button p {{ font-size: .88rem; }}
.small {{ color: #6B5A6E; font-size: .9rem; }}
/* the one thing to do now: Penny's yellow line, and a glow on what to tap */
.do {{ display: inline-block; background: #FFE08A; border-radius: 12px; padding: .3rem .8rem; margin-top: .35rem; font-size: 1.2rem; font-weight: 800; }}
.do i {{ display: inline-block; font-style: normal; animation: poke .8s infinite alternate ease-in-out; }}
.react:empty {{ display: none; }}
.st-key-act button:not(:disabled), .st-key-win_next button, .st-key-crowd button:not(:disabled) {{ animation: glow 1.5s infinite; border-color: #E5A800; }}
@keyframes glow {{ 0%, 100% {{ box-shadow: 0 0 0 0 rgba(245,180,0,.75); }} 50% {{ box-shadow: 0 0 0 7px rgba(245,180,0,.18); }} }}
@keyframes poke {{ to {{ transform: translateX(5px); }} }}
.comic {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: .5rem; margin: .9rem 0 .4rem; }}
.comic div {{ background: white; border: 2px solid {MAUVE_LIGHT}; border-radius: 18px; padding: .9rem .3rem; text-align: center; font-weight: 700;
             color: {MAUVE_DARK}; line-height: 1.25; animation: pop .5s ease-out backwards; }}
.comic div:nth-child(2) {{ animation-delay: .5s; }} .comic div:nth-child(3) {{ animation-delay: 1s; border-color: #E5A800; background: #FFF9E5; }}
.comic b {{ display: block; font-size: 2.5rem; line-height: 1.35; white-space: nowrap; letter-spacing: -.3rem; }}
.road {{ position: relative; height: 64px; border-radius: 18px; margin: 2.6rem 0 .5rem; overflow: visible; font-weight: 800; color: white;
        background: linear-gradient(90deg, {GOOD} 0 40%, {BAD} 40% 100%); }}
.road span {{ position: absolute; top: 50%; transform: translate(-50%, -50%); font-size: 1.15rem; opacity: .92; }}
.road .gate {{ position: absolute; left: 40%; top: -9px; bottom: -9px; width: 6px; margin-left: -3px; background: {MAUVE_DARK}; border-radius: 3px; }}
.road .who {{ position: absolute; top: -34px; transform: translateX(-50%); font-size: 2.7rem; line-height: 1; transition: left .9s cubic-bezier(.3,1.4,.5,1);
             filter: drop-shadow(0 3px 3px rgba(0,0,0,.25)); }}
.road .was {{ position: absolute; top: -30px; transform: translateX(-50%); font-size: 2.3rem; line-height: 1; opacity: .3; filter: grayscale(1); }}
.slots {{ display: flex; justify-content: center; align-items: center; gap: .6rem; font-size: 1.5rem; font-weight: 800; color: {MAUVE_DARK}; margin: .3rem 0 .6rem; }}
.slots div {{ width: 74px; height: 60px; border: 3px dashed {MAUVE}; border-radius: 14px; display: grid; place-items: center; font-size: 1.9rem; background: white; }}
.slots div.full {{ border-style: solid; background: #FFF6DA; animation: pop .35s ease-out; }}
.plastic {{ max-width: 330px; margin: .3rem auto .8rem; border-radius: 20px; padding: 1rem 1.2rem; color: white;
           background: linear-gradient(135deg, {MAUVE_DARK}, {MAUVE} 70%, #B784B3); box-shadow: 0 8px 20px rgba(94,58,92,.25); }}
.plastic .top {{ display: flex; justify-content: space-between; font-size: 1.6rem; line-height: 1.2; }} .plastic .top b {{ font-size: 1.15rem; align-self: center; }}
.plastic .fill {{ height: 20px; border-radius: 10px; background: rgba(255,255,255,.25); margin: .8rem 0; overflow: hidden; }}
.plastic .fill i {{ display: block; height: 100%; background: #FFD54A; border-radius: 10px; transition: width .8s ease; }}
.plastic .row {{ display: flex; justify-content: space-between; font-size: 1.05rem; font-weight: 700; }}
.rings {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: .5rem; margin: .6rem 0; }}
.rings div {{ text-align: center; font-weight: 700; color: {MAUVE_DARK}; font-size: .95rem; line-height: 1.3; }}
.rings b {{ width: 84px; height: 84px; margin: 0 auto .3rem; border-radius: 50%; display: grid; place-items: center; font-size: 1.25rem; }}
.scene {{ display: block; margin: 0 auto; width: 210px; height: 170px; }}
.town {{ display: grid; grid-template-columns: auto 1fr auto 1fr auto; align-items: center; gap: .3rem; margin: .6rem 0; }}
.town > span {{ text-align: center; font-size: 2.9rem; line-height: 1.15; }} .town small {{ display: block; font-size: .95rem; font-weight: 700; color: {MAUVE_DARK}; }}
.town img {{ width: 120px; height: 120px; }} .town .mid {{ font-size: 2.2rem; }} .town .empty {{ opacity: .35; }}
.wire {{ height: 8px; border-radius: 4px; background: repeating-linear-gradient(90deg, {MAUVE_LIGHT} 0 8px, transparent 8px 16px); }}
.wire.on {{ background: repeating-linear-gradient(90deg, #E5A800 0 8px, #FFE08A 8px 16px); background-size: 200% 100%; animation: flow 1s infinite linear; }}
@keyframes flow {{ to {{ background-position: 16px 0; }} }}
.meterbar {{ height: 12px; border-radius: 6px; background: {MAUVE_LIGHT}; overflow: hidden; margin: .5rem 0 .8rem; }} .meterbar i {{ display: block; height: 100%; background: #F5C542; }}
.st-key-doors button {{ min-height: 6.6rem; }} .st-key-tiles button {{ min-height: 6rem; }}
.st-key-doors button p, .st-key-tiles button p {{ line-height: 1.35; }}
.scenecard {{ text-align: center; font-size: 3.2rem; line-height: 1.3; }}
.phone .uses {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: .3rem; margin: .6rem 0; font-size: .9rem; font-weight: 700; line-height: 1.25; }}
.phone .uses b {{ display: block; font-size: 1.9rem; }}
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


def bubble(text: str, mood: str, size: str = "", do: str = "") -> str:
    """Penny's words. `do` is the one thing to do now, in yellow, always in the same place."""
    # The class changes with the words, so the bubble pops again each time she says something new
    pop = st.session_state.setdefault("pop", {"text": text + do, "n": 0})
    if pop["text"] != text + do:
        pop.update(text=text + do, n=1 - pop["n"])
    action = f'<div class="do"><i>👉</i> {html.escape(do)}</div>' if do else ""
    return (f'<div class="penny {size}">{penny(mood)}<div class="bubble say{pop["n"]}" role="status">'
            f'<div class="react">{html.escape(text)}</div>{action}</div></div>')


def say(text: str, mood: str = "talk", do: str = ""):
    """Penny's advice for this moment, at the top of the screen."""
    st.session_state.guide.markdown(bubble(text, mood, do=do), unsafe_allow_html=True)


def act():
    """A box whose buttons glow: what the visitor should tap now. Use it once on a screen."""
    return st.container(key="act")


def words(level: str):
    for word, meaning in WORDS[level].items():
        draw(f'<div class="word">📖 <b>{word}</b>: {meaning}</div>')


def level_top(level: str, help_text: str):
    """Home button, stars and help on one line, then Penny. The first time, three pictures explain the level."""
    emoji, name = LEVELS[level]
    seen = st.session_state.intro
    with st.container(key="hud", horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
        st.button("🏠", key="home", help="Back to the map", on_click=go_to, args=("game",))
        st.session_state.hud = st.empty()
        draw_hud(level)
        with st.popover("❓", help="Ask Penny"):
            words(level)
            st.write(help_text)
            st.button("🐷 Explain it again", key="explain", on_click=seen.pop, args=(level, None))
    draw(f'<div class="goal"><h2>{emoji} {html.escape(name)}</h2></div>')
    if level in seen:
        st.session_state.guide = st.empty()
        return
    mood, goal, pictures = INTROS[level]
    comic(pictures)
    draw(bubble(goal, mood, "large"))
    with act():
        st.button("Let's play ▶", key="intro_next", type="primary", width="stretch", on_click=seen.__setitem__, args=(level, True))
    st.stop()


def comic(pictures: list[tuple[str, str]]):
    """Three pictures, one after the other, that tell what is going on."""
    draw('<div class="comic">' + "".join(f"<div><b>{p}</b>{html.escape(t)}</div>" for p, t in pictures) + "</div>")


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
    keys = list(LEVELS)
    following = keys[keys.index(level) + 1] if level != keys[-1] else "game"
    with st.container(key="win_next"):
        st.button("🏆 Finish" if following == "game" else "Next level ▶", key="next", type="primary", width="stretch",
                  on_click=go_to, args=(following,))
    st.button("🔁 Play again", key="again", type="tertiary", width="stretch", on_click=again, args=(level,))


def panel_top(panel: str, help_text: str):
    """The four panels in one row, then room for Penny. The help waits at the foot of the page."""
    with st.container(key="nav"):
        for (key, (emoji, name, _)), c in zip(PANELS.items(), st.columns(len(PANELS))):
            c.button(f"{emoji}  \n{name}", key=f"nav_{key}", width="stretch", type="primary" if key == panel else "secondary",
                     on_click=go_to, args=(key,))
    st.session_state.help = help_text
    st.session_state.guide = st.empty()


def help_box():
    text = st.session_state.pop("help", "")
    if text:
        with st.popover("❓ What is this?", type="tertiary"):
            st.write(text)


def finished(panel: str):
    if panel not in st.session_state.visited:
        st.session_state.visited.append(panel)


def home():
    """The four panels as a path: finished ones are ticked, and the next one glows."""
    done = [k for k in JOURNEY if k in st.session_state.visited or (k == "game" and st.session_state.stars)]
    following = next((k for k in JOURNEY if k not in done), None)
    draw('<div class="hero"><h1>Credit Quest</h1></div>')
    draw(f'<div class="town"><span>🙋<small>Customer</small></span><i class="wire on"></i>{penny("cheer" if following is None else "hello")}'
         '<i class="wire on"></i><span>🏦<small>Bank</small></span></div>')
    draw(f'<div class="center" style="margin-bottom:.8rem"><div class="do"><i>👉</i> {"All done! Tap any box" if following is None else f"Tap box {JOURNEY.index(following) + 1}"}</div></div>')
    with st.container(key="doors"):
        spots = [*st.columns(2), *st.columns(2)]
        for i, (key, spot) in enumerate(zip(JOURNEY, spots), 1):
            emoji, name, what = PANELS[key]
            with spot, (act() if key == following else st.container()):
                st.button(f"{emoji}  \n**{'✅' if key in done else i} {name}**  \n{what}", key=f"door_{key}", width="stretch",
                          type="primary" if key == following else "secondary", on_click=go_to, args=(key,))
    draw('<p class="center small">A student project. The people are made up. Not real lending advice.</p>')


def game():
    upcoming, started = next_level(), bool(st.session_state.stars)
    panel_top("game", "Each level is a tiny game about how banks decide. Finish all seven to win every star.")
    if upcoming is None:
        say("You did it! Now you know how a bank's computer thinks.", "cheer", "Tap 🏦 Bank next")
        draw(f'<div class="hero"><p>🏆 {rank()} · ⭐ {total()} of {MAX_STARS}</p></div>')
        if total() < MAX_STARS:
            draw('<p class="center small">Replay a level to win its missing stars.</p>')
    else:
        say(f"{rank()} · ⭐ {total()} of {MAX_STARS}" if started else "Learn how banks decide who gets a loan.", "hello", "Tap Play")
        emoji, name = LEVELS[upcoming]
        with act():
            st.button(f"▶ Play {list(LEVELS).index(upcoming) + 1}: {emoji} {name}", key="play_next", type="primary", width="stretch",
                      on_click=go_to, args=(upcoming,))
    draw(f'<div class="meterbar"><i style="width:{100 * len(st.session_state.stars) / len(LEVELS):.0f}%"></i></div>')
    with st.container(key="map", horizontal=True, horizontal_alignment="center"):
        for i, (key, (emoji, name)) in enumerate(LEVELS.items(), 1):
            won = st.session_state.stars.get(key)
            st.button(f"{emoji}  \n{i}. {name}  \n{'⭐' * won if won else '· · ·'}", key=f"map_{key}", width=155,
                      on_click=go_to, args=(key,))


# ---------- game pieces ----------
def card(body: str, kind: str = ""):
    draw(f'<div class="card {kind}">{body}</div>')


def dots(done: list[str], length: int):
    """Progress through a round: one mark for each turn."""
    draw(f'<div class="dots">{"".join(done)}{"⚪" * (length - len(done))}</div>')


def verdict(yes: bool, text: str = ""):
    draw(f'<div class="verdict {"good" if yes else "bad"}">{"✅ YES" if yes else "❌ NO"}{" · " + html.escape(text) if text else ""}</div>')


def risk_road(p: float, cutoff: float, was: float | None = None):
    """A road with a gate: left of it the bank says yes. The two sides are stretched so that the gate always stands in the same
    place, so the picture shows which side someone is on and which way they moved, not exact numbers. A grey face marks the start."""
    at = lambda v: min(max(40 * v / cutoff if v < cutoff else 40 + 60 * (v - cutoff) / (1 - cutoff), 5), 95)  # noqa: E731
    start = f'<div class="was" style="left:{at(was):.0f}%">😟</div>' if was is not None and abs(at(was) - at(p)) > 3 else ""
    draw(f'<div class="road" role="img" aria-label="Risk {p:.0%}. The bank says yes below {cutoff:.0%}.">'
         f'<span style="left:20%">👍 YES</span><span style="left:70%">👎 NO</span><div class="gate"></div>{start}'
         f'<div class="who" style="left:{at(p):.0f}%">{"😀" if p < cutoff else "😟"}</div></div>')


def slots(picks: list[str], length: int):
    """Empty boxes that fill up with the emoji of each pick."""
    boxes = [f'<div class="full">{p.split(" ")[0]}</div>' for p in picks] + ["<div></div>"] * (length - len(picks))
    draw(f'<div class="slots">{"<span>+</span>".join(boxes)}</div>')


def credit_card(limit: str = "?", used: float | None = None, paid: str = "?", late: tuple | None = None):
    """The pretend card, filled in answer by answer."""
    draw(f'<div class="plastic"><div class="top"><span>💳</span><b>limit {html.escape(limit)}</b></div>'
         f'<div class="fill"><i style="width:{100 * (used or 0):.0f}%"></i></div>'
         f'<div class="row"><span>🪙 pays {html.escape(paid)}</span><span>{"⏰ ?" if late is None else "".join("⏰" if m else "✅" for m in reversed(late))}</span></div></div>')


def rings(items: list[tuple[str, str, float, bool]]):
    """Small dials: (value in the middle, what it is, how full, is it good?)."""
    draw('<div class="rings">' + "".join(
        f'<div><b style="background:radial-gradient(#FBF7FC 57%,transparent 59%),conic-gradient({GOOD if good else BAD} {share:.0%},#E9E1EA 0)">{value}</b>'
        f'{"👍" if good else "⚠️"} {html.escape(text)}</div>' for value, text, share, good in items) + "</div>")


def vault(mood: str):
    """The bank's vault: "locked", "alarm" when a wrong key is tried, or "open"."""
    light = {"locked": "#F5C542", "alarm": BAD, "open": GOOD}[mood]
    door = ('<g transform="translate(-52 0)"><ellipse cx="105" cy="85" rx="16" ry="56" class="d"/><ellipse cx="101" cy="85" rx="9" ry="42" class="e"/></g>'
            '<g font-size="30"><text x="86" y="78">📁</text><text x="116" y="78">📁</text><text x="101" y="114">📁</text></g>' if mood == "open" else
            '<circle cx="115" cy="85" r="56" class="d"/><circle cx="115" cy="85" r="43" class="e"/><g class="wheel"><path d="M115 57v56M87 85h56" stroke="#5E3A5C" '
            'stroke-width="7" stroke-linecap="round"/><circle cx="115" cy="85" r="13" fill="#F5C542" stroke="#5E3A5C" stroke-width="4"/></g>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 230 180"><style>.d{{fill:#C98BC9;stroke:#5E3A5C;stroke-width:5}}.e{{fill:#E8C3E8;stroke:#5E3A5C;stroke-width:3}}'
           f'.wheel{{transform-origin:115px 85px;animation:turn 4s infinite ease-in-out}}.shake{{animation:shake .12s 10 alternate}}.lamp{{animation:lamp .35s {"infinite" if mood == "alarm" else "1"} alternate}}'
           '@keyframes turn{50%{transform:rotate(50deg)}}@keyframes shake{from{transform:translateX(-4px)}to{transform:translateX(4px)}}@keyframes lamp{from{opacity:.2}}'
           '@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>'
           f'<g class="{"shake" if mood == "alarm" else ""}"><rect x="30" y="14" width="170" height="146" rx="18" fill="#8E5B8A" stroke="#5E3A5C" stroke-width="5"/>'
           '<path d="M52 162v12M178 162v12" stroke="#5E3A5C" stroke-width="12" stroke-linecap="round"/>'
           f'<circle cx="115" cy="85" r="58" fill="#3E2540"/>{door}<circle class="lamp" cx="183" cy="32" r="9" fill="{light}" stroke="#5E3A5C" stroke-width="3"/></g></svg>')
    words = {"locked": "The vault is locked", "alarm": "Alarm! The wrong key was refused", "open": "The vault is open"}[mood]
    draw(f'<img class="scene" alt="{words}" src="data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}">')


def joining(customer: tuple[str, str] | None, bank_name: str | None, joined: bool = False):
    """The customer on the left, the bank on the right, and a wire that lights up once they are joined."""
    face, name = customer or ("👤", "Who?")
    wire = f'<i class="wire {"on" if joined else ""}"></i>'
    draw(f'<div class="town"><span class="{"" if customer else "empty"}">{face}<small>{html.escape(name)}</small></span>{wire}'
         f'<span class="mid">{"🔗" if joined else "❔"}</span>{wire}<span class="{"" if bank_name else "empty"}">🏦<small>{html.escape(bank_name or "Which?")}</small></span></div>')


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
