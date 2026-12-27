"""Look and feel for the dashboard: mauve theme, game state (XP, badges, ranks) and small HTML pieces.

Kept apart from streamlit_app.py so the app file reads as the story of each level.
"""
import html

import altair as alt
import pandas as pd
import streamlit as st

MAUVE = "#8E5B8A"
MAUVE_DARK = "#5E3A5C"
MAUVE_LIGHT = "#E8D3EA"
GOOD = "#3E8E6E"
BAD = "#C0475B"

LEVELS = [
    ("start", "🏠", "Start here"),
    ("selfcheck", "📝", "Level 1 · Credit self-check"),
    ("detective", "🔍", "Level 2 · Risk detective"),
    ("fairness", "⚖️", "Level 3 · Fairness guardian"),
    ("radar", "📡", "Level 4 · Early-warning radar"),
    ("thinfile", "🌱", "Level 5 · Thin-file pioneer"),
    ("ethics", "🛡️", "Level 6 · Ethics council"),
    ("vault", "🔐", "Level 7 · Security lab"),
]

BADGES = {
    "selfcheck": ("📝", "Self-aware", "Finish the credit self-check"),
    "detective": ("🔄", "Decision flipper", "Turn a declined applicant into an approval"),
    "fairness": ("⚖️", "Fairness guardian", "Lift age disparate impact to 0.8+ without raising cost"),
    "radar": ("📡", "Radar operator", "Spot which customer defaulted"),
    "thinfile": ("🌱", "Thin-file pioneer", "Get a no-history applicant approved"),
    "ethics": ("🛡️", "Ethics champion", "Run every ethics check"),
    "vault": ("🔐", "Vault keeper", "Try all four break-ins and see them blocked"),
}
XP_PER_BADGE = 100
LENDER_REPORT_URL = "https://lender-model-report.vercel.app"
RANKS = [(0, "Trainee"), (200, "Junior analyst"), (400, "Risk analyst"), (600, "Chief risk officer")]


# ---------- game state ----------
def init_state():
    st.session_state.setdefault("badges", [])
    st.session_state.setdefault("bonus_xp", 0)


def award(key: str):
    if key not in st.session_state.badges:
        st.session_state.badges.append(key)
        emoji, name, _ = BADGES[key]
        st.toast(f"{emoji} Badge unlocked: {name}  (+{XP_PER_BADGE} XP)")
        st.balloons()


def bonus(points: int, why: str):
    st.session_state.bonus_xp += points
    st.toast(f"+{points} XP · {why}")


def xp() -> int:
    return len(st.session_state.badges) * XP_PER_BADGE + st.session_state.bonus_xp


def rank() -> tuple[str, int | None]:
    """Current rank name and XP needed for the next one (None at the top)."""
    current, nxt = RANKS[0][1], None
    for need, name in RANKS:
        if xp() >= need:
            current = name
        elif nxt is None:
            nxt = need
    return current, nxt


# ---------- styling ----------
CSS = f"""
<style>
.block-container {{ padding-top: 2rem; max-width: 1200px; }}
.hero {{ background: linear-gradient(135deg, {MAUVE_DARK} 0%, {MAUVE} 55%, #C9A3CF 100%);
        color: white; border-radius: 20px; padding: 1.4rem 1.8rem; margin-bottom: 1.2rem;
        box-shadow: 0 8px 24px rgba(94,58,92,.25); }}
.hero h1 {{ color: white; margin: 0; font-size: 2rem; }}
.hero p {{ margin: .3rem 0 0; opacity: .92; font-size: 1.05rem; }}
.card {{ background: white; border: 1px solid {MAUVE_LIGHT}; border-radius: 16px; padding: 1rem 1.2rem;
        margin-bottom: .7rem; box-shadow: 0 2px 8px rgba(94,58,92,.07); }}
.card h4 {{ margin: 0 0 .3rem; color: {MAUVE_DARK}; }}
.card.good {{ border-left: 6px solid {GOOD}; }}
.card.bad {{ border-left: 6px solid {BAD}; }}
.card.mission {{ border: 2px dashed {MAUVE}; background: #FDF6FE; }}
.card.done {{ border: 2px solid {GOOD}; background: #F1FAF5; }}
.pill {{ display: inline-block; padding: .25rem .7rem; border-radius: 999px; margin: .15rem;
        background: {MAUVE_LIGHT}; color: {MAUVE_DARK}; font-size: .85rem; font-weight: 600; }}
.pill.locked {{ background: #EEE; color: #999; }}
.player {{ background: linear-gradient(160deg, {MAUVE_DARK}, {MAUVE}); color: white; border-radius: 16px;
          padding: .9rem 1rem; margin-bottom: .8rem; }}
.player .rank {{ font-size: 1.15rem; font-weight: 700; }}
.xpbar {{ background: rgba(255,255,255,.25); border-radius: 999px; height: 10px; margin: .4rem 0; }}
.xpbar > div {{ background: #F5D0F2; height: 10px; border-radius: 999px; }}
.meter {{ position: relative; height: 18px; border-radius: 999px; margin: .6rem 0 .2rem;
         background: linear-gradient(90deg, {GOOD} 0%, #E7C46A 45%, {BAD} 100%); }}
.meter .mark {{ position: absolute; top: -6px; width: 4px; height: 30px; background: {MAUVE_DARK}; border-radius: 2px; }}
.meter .cut {{ position: absolute; top: -3px; width: 2px; height: 24px; background: white; opacity: .9; }}
.big {{ font-size: 2.6rem; font-weight: 800; color: {MAUVE_DARK}; line-height: 1; }}
.muted {{ color: #7A6A7D; font-size: .9rem; }}
div[data-testid="stMetric"] {{ background: white; border: 1px solid {MAUVE_LIGHT}; border-radius: 14px; padding: .6rem .9rem; }}
</style>
"""


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


def hero(emoji: str, title: str, subtitle: str):
    st.markdown(f'<div class="hero"><h1>{emoji} {html.escape(title)}</h1><p>{html.escape(subtitle)}</p></div>',
                unsafe_allow_html=True)


def card(title: str, body: str = "", kind: str = ""):
    st.markdown(f'<div class="card {kind}"><h4>{html.escape(title)}</h4>{body}</div>', unsafe_allow_html=True)


def mission(text: str, done: bool, badge_key: str):
    emoji, name, _ = BADGES[badge_key]
    status = f"✅ Complete · {emoji} {name}" if done else f"🎯 Mission · reward {emoji} {name}"
    card(status, f"<div>{html.escape(text)}</div>", "done" if done else "mission")


def risk_meter(p: float, threshold: float, label: str = "Risk of default"):
    """A horizontal meter: green (safe) to red (risky), with the decision cut-off marked."""
    pos = min(max(p, 0), 1) * 100
    cut = min(max(threshold, 0), 1) * 100
    st.markdown(
        f'<div class="muted">{label}: <b>{p:.0%}</b> · cut-off {threshold:.0%}</div>'
        f'<div class="meter"><div class="cut" style="left:{cut}%"></div><div class="mark" style="left:calc({pos}% - 2px)"></div></div>'
        f'<div class="muted" style="display:flex;justify-content:space-between"><span>safe</span><span>risky</span></div>',
        unsafe_allow_html=True)


def signed_bars(values: pd.Series, up_label: str = "pushes risk up", down_label: str = "pulls risk down"):
    """Horizontal bars sorted by size: red for risk-raising values, green for risk-lowering ones."""
    d = values.rename("value").reset_index().rename(columns={"index": "feature"})
    d.columns = ["feature", "value"]
    d["effect"] = d["value"].map(lambda v: up_label if v > 0 else down_label)
    chart = alt.Chart(d).mark_bar(cornerRadius=4).encode(
        x=alt.X("value:Q", title=None),
        y=alt.Y("feature:N", sort=alt.EncodingSortField("value", order="descending"), title=None),
        color=alt.Color("effect:N", scale=alt.Scale(domain=[up_label, down_label], range=[BAD, GOOD]),
                        legend=alt.Legend(orient="bottom", title=None)),
        tooltip=["feature", alt.Tooltip("value:Q", format=".3f")],
    ).properties(height=max(160, 28 * len(d)))
    st.altair_chart(chart, width="stretch")


def sidebar():
    """Level picker, with an empty slot at the top for the player card (filled by player_card at the
    end of the run, so badges won in this run already show). Returns the chosen level and the slot.
    The slot is passed around, not kept in this module, because all visitors share the module."""
    with st.sidebar:
        slot = st.container()
        st.divider()
        names = {k: f"{e}  {t}" for k, e, t in LEVELS}   # fixed labels, so the choice survives reruns
        choice = st.radio("Choose a level", list(names), format_func=names.get,
                          label_visibility="collapsed", key="level")
        st.divider()
        st.caption("UCI Taiwan credit data (2005) and synthetic UPI data. A learning project, not for real lending decisions.")
        st.link_button("Check your own model", LENDER_REPORT_URL, icon="📊", width="stretch")
    return choice, slot


def player_card(slot):
    """Player rank, XP bar and badge shelf, drawn into the slot sidebar() left at the top."""
    with slot:
        name, nxt = rank()
        pct = 100 if nxt is None else int(100 * xp() / nxt)
        st.markdown(
            f'<div class="player"><div class="muted" style="color:#F3E4F4">Player rank</div>'
            f'<div class="rank">{name}</div><div class="xpbar"><div style="width:{pct}%"></div></div>'
            f'<div>{xp()} XP' + ("" if nxt is None else f' · next rank at {nxt}') + '</div></div>',
            unsafe_allow_html=True)
        shelf = "".join(
            f'<span class="pill{"" if k in st.session_state.badges else " locked"}" title="{html.escape(how)}">{e} {html.escape(n)}</span>'
            for k, (e, n, how) in BADGES.items())
        st.markdown(f"**Badges {len(st.session_state.badges)}/{len(BADGES)}**<br>{shelf}", unsafe_allow_html=True)
