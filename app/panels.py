"""The bank, connect and dashboard panels. The customer panel is the game in streamlit_app.py.

The visitor plays both sides: first the bank, then the customer. Each visitor gets their own banks and made-up
customers, which are deleted when the visit ends unless they choose to save them (saving.py). The rules live in credit_risk.connect; this file draws the screens.
"""
import html
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

import ui
from credit_risk import connect
from credit_risk.connect import BANKS, PEOPLE
from credit_risk.vault import AccessDenied, new_master_key

LOADED = Path(__file__).stat().st_mtime_ns      # which version of this file is running; see streamlit_app.py


def state() -> dict:
    if "panels" not in st.session_state:
        folder = tempfile.TemporaryDirectory(prefix="credit-quest-banks-")     # removed when the session ends
        master = new_master_key()
        store, keys = connect.set_up(Path(folder.name), master)
        st.session_state.panels = fresh(folder, store, keys, master)
    return st.session_state.panels


def fresh(folder, store, keys: dict[str, str], master: bytes) -> dict:
    return dict(folder=folder, store=store, keys=keys, master=master, vaults={}, bank="bank-a", tried=None, note=None,
                ask_bank=None, ask_who=None, links={}, open=None, viewer="customer")


def vault_of(s: dict, bank: str):
    """Opened once in each visit, so the security log does not fill up with every tap."""
    if bank not in s["vaults"]:
        s["vaults"][bank] = s["store"].open(bank, s["keys"][bank])
    return s["vaults"][bank]


def badge(who: str) -> str:
    return f'{PEOPLE[who]["face"]} {PEOPLE[who]["name"]}'


# ---------- bank ----------
def bank():
    s = state()
    ui.panel_top("bank", "Banks keep facts about people. Each bank has its own lock, so no bank can read another bank's files. "
                         "Everyone here is made up.")

    def pick(b: str):
        s.update(bank=b, tried=None, note=None)

    def unlock(with_key_of: str):
        """Really try to open this bank's vault with that bank's key."""
        try:
            s["store"].open(s["bank"], s["keys"][with_key_of])
            s.update(tried="mine", note=None)
        except AccessDenied:
            s.update(tried="other", note=None)

    def add(who: str):
        connect.save_customer(vault_of(s, s["bank"]), who)
        s.update(tried=None, note=f"{PEOPLE[who]['name']}'s file is locked away!")

    for b, c in zip(BANKS, st.columns(len(BANKS))):
        c.button(f"🏦 {BANKS[b]}", key=f"bank_{b}", width="stretch", type="primary" if b == s["bank"] else "secondary",
                 on_click=pick, args=(b,))
    me = s["bank"]
    other = next(b for b in BANKS if b != me)
    vault = vault_of(s, me)
    people = connect.customers(vault)
    opened = s["tried"] == "mine"
    if s["note"]:
        ui.say(s["note"], "cheer")
    elif not people:
        ui.say("This bank is empty. Add its first customer!", "hello")
    elif opened:
        ui.say(f"{BANKS[me]}'s own key fits, so it can read its files.", "cheer")
    elif s["tried"] == "other":
        ui.say(f"{BANKS[other]}'s key doesn't fit! And {BANKS[me]} can see somebody tried.", "cheer")
    else:
        ui.say("These files are locked. Try a key!", "talk")
    if people:
        ui.draw('<div class="files">' + "".join(
            f'<div class="card good"><div class="face">{PEOPLE[w]["face"]}</div><b>{PEOPLE[w]["name"]}</b>'
            f'<div class="small">card limit {connect.read_customer(vault, w)["limit"]:,}</div></div>' if opened else
            f'<div class="card {"bad" if s["tried"] == "other" else ""}"><div class="face">🔒</div><b>No. {w[1:]}</b>'
            f'<div class="small code">{vault.path(w).read_bytes()[12:17].hex(" ")}</div></div>' for w in people) + "</div>")
        a, b = st.columns(2)
        a.button(f"🗝️ {BANKS[me]}'s key", key="key_mine", width="stretch", disabled=opened, on_click=unlock, args=(me,))
        b.button(f"🥷 {BANKS[other]}'s key", key="key_other", width="stretch", disabled=s["tried"] == "other", on_click=unlock, args=(other,))
    taken = {w for b in BANKS for w in connect.customers(vault_of(s, b))}
    free = [w for w in PEOPLE if w not in taken]
    if free:
        ui.draw('<div class="step">➕ Add a customer</div>')
        for w, c in zip(free, st.columns(2)):
            c.button(badge(w), key=f"add_{w}", width="stretch", on_click=add, args=(w,))
    if people:
        def to_connect():
            s.update(ask_bank=me, ask_who=None, note=None)
            ui.go_to("connect")
        st.button("🔗 Connect a customer ▶", key="to_connect", type="primary", width="stretch", on_click=to_connect)
    with st.expander("🔬 Security log"):
        st.write("The seal is unbroken." if vault.audit.is_intact() else "⚠️ This log has been edited.")
        log(vault)
        st.caption("Each file is locked with AES-256-GCM and a key only this bank has. How it works: SECURITY.md in the repo.")
    with st.container(horizontal=True, horizontal_alignment="center"):
        st.link_button("📊 Got your own model? Test it", ui.LENDER_REPORT_URL, type="tertiary")


def log(vault, only: str = ""):
    rows = [e for e in vault.audit.entries() if only in e["action"]]
    table = pd.DataFrame(rows, columns=["time", "action", "allowed"]).iloc[::-1].head(12)
    table["allowed"] = table["allowed"].map({True: "yes", False: "refused"})
    st.dataframe(table, hide_index=True)


# ---------- connect ----------
def join():
    s = state()
    ui.panel_top("connect", "A bank may only use a customer's facts for the dashboard after that customer says yes. "
                            f"The yes ends after {connect.DAYS} days, and the customer can stop it any time.")

    def go_back():
        s.update(ask_who=None) if s["ask_who"] else s.update(ask_bank=None)

    if s["ask_bank"] is None:
        ui.say("Let's join a customer to their bank. Which bank is it?", "hello")
        for b in BANKS:
            n = len(connect.customers(vault_of(s, b)))
            st.button(f"🏦 {BANKS[b]} · {n} customer{'' if n == 1 else 's'}", key=f"ask_{b}", width="stretch", disabled=not n,
                      on_click=s.update, kwargs=dict(ask_bank=b, said_no=False))
        return
    bank_name = BANKS[s["ask_bank"]]
    vault = vault_of(s, s["ask_bank"])
    if s["ask_who"] is None:
        ui.say(f"Which {bank_name} customer?", "talk")
        for w in connect.customers(vault):
            joined = w in s["links"]
            st.button(f"{badge(w)}{' · 🔗 connected' if joined else ''}", key=f"who_{w}", width="stretch",
                      on_click=see if joined else s.update, args=(s, w) if joined else (),
                      kwargs={} if joined else dict(ask_who=w, said_no=False))
        st.button("◀ Another bank", key="back", type="tertiary", width="stretch", on_click=go_back)
        return
    who = s["ask_who"]
    name = PEOPLE[who]["name"]
    if who in s["links"]:
        ui.say(f"Connected! {name} and {bank_name} now see the same dashboard.", "cheer")
        ui.draw(f'<div class="joined"><span>{PEOPLE[who]["face"]}<small>{name}</small></span><i></i><b>🔗</b><i></i>'
                f'<span>🏦<small>{bank_name}</small></span></div>')
        st.button("📊 Open the dashboard ▶", key="see", type="primary", width="stretch", on_click=see, args=(s, who))
        return

    def yes():
        s["links"][who] = dict(bank=s["ask_bank"], key=connect.say_yes(vault, who))

    ui.say(f"That's fine! No yes, no dashboard. {name} decides." if s.get("said_no") else
           f"Now you are {name}, and your phone buzzes. What do you say?", "think")
    uses = "".join(f"<li>{u}</li>" for u in connect.USES)
    ui.draw(f'<div class="phone"><div class="face">{PEOPLE[who]["face"]}</div><b>Hi {name}! {bank_name} wants to make you a dashboard.</b>'
            f'<p>It will use:</p><ul>{uses}</ul><p class="small">⏳ Ends after {connect.DAYS} days · ✋ Stop any time</p></div>')
    a, b = st.columns(2)
    a.button("👎 No", key="say_no", width="stretch", on_click=s.update, kwargs=dict(said_no=True))
    b.button("👍 Yes, connect", key="say_yes", type="primary", width="stretch", on_click=yes)
    st.button("◀ Another customer", key="back", type="tertiary", width="stretch", on_click=go_back)


def see(s: dict, who: str):
    s.update(open=who, ask_who=None, viewer="customer")
    ui.go_to("dashboard")


# ---------- dashboard ----------
def dashboard(score):
    """`score` turns a customer's row into their score, risk, reasons, best move and the bank's line."""
    s = state()
    ui.panel_top("dashboard", "The customer and their bank look at the same facts. The score is a toy score, not CIBIL. 650 or more is a yes.")
    links = s["links"]
    if not links:
        ui.say("Nobody is connected yet. Join a customer to a bank first!", "think")
        st.button("🔗 Connect a customer ▶", key="to_connect", type="primary", width="stretch", on_click=ui.go_to, args=("connect",))
        return
    who = s["open"] if s["open"] in links else next(iter(links))
    if len(links) > 1:
        for w, c in zip(links, st.columns(len(links))):
            c.button(badge(w), key=f"open_{w}", width="stretch", type="primary" if w == who else "secondary",
                     on_click=s.update, kwargs=dict(open=w))
    link = links[who]
    bank_name, vault = BANKS[link["bank"]], vault_of(s, link["bank"])
    as_bank = s["viewer"] == "bank"
    a, b = st.columns(2)
    a.button(f"{badge(who)} sees", key="as_customer", width="stretch", type="secondary" if as_bank else "primary",
             on_click=s.update, kwargs=dict(viewer="customer"))
    b.button(f"🏦 {bank_name} sees", key="as_bank", width="stretch", type="primary" if as_bank else "secondary",
             on_click=s.update, kwargs=dict(viewer="bank"))
    try:
        file = connect.open_dashboard(vault, who, None if as_bank else link["key"])
    except AccessDenied:                              # the yes has ended
        ui.say("This yes has ended, so the dashboard is closed. Connect again to open it.", "oops")
        links.pop(who)
        return
    person, r = file["person"], score(connect.to_row(file["person"]))
    good, name = r["score"] >= 650, person["name"]
    move, gain = r["best"]
    if as_bank:
        ui.say(f"{name} is doing well. A thank-you would be nice!" if good and not any(person["late"]) else
               f"{name} is still a yes, but keep an eye on this one." if good else
               f"{name} may need help. Call before the next bill, kindly!", "cheer" if good else "think")
        ui.risk_meter(r["risk"], r["line"])
        ui.verdict(good, "safe to lend" if good else "help first")
    else:
        ui.say(f"Great habits, {name}! Keep going." if good and gain < 5 else
               f"Hi {name}! {'You are a yes.' if good else 'Not a yes yet, but you can fix it.'} Your best next step is below.",
               "cheer" if good else "hello")
        ui.score_dial(r["score"])
        if gain >= 5:
            ui.draw(f'<div class="word">🚀 <b>{html.escape(move)}</b> could add <b>{gain} points</b></div>')
    ui.six_months(person["used"], person["late"])
    ui.pushes(r["pushes"])
    if as_bank:
        ui.draw(f'<div class="step small">✅ {name} said yes. It ends on {file["until"]:%d %b %Y}.</div>')
    else:
        looks = sum(e["action"] == f"bank opens dashboard {who}" and e["allowed"] for e in vault.audit.entries())
        ui.draw(f'<div class="step small">👀 {bank_name} looked {looks} time{"" if looks == 1 else "s"} · ends on {file["until"]:%d %b %Y}</div>')

        def stop():
            connect.say_stop(vault, who, link["key"])
            links.pop(who)
            s.update(open=None, ask_bank=link["bank"], ask_who=None)
        st.button("✋ Stop sharing", key="stop", width="stretch", on_click=stop)
    with st.expander("🔬 The numbers, and who looked"):
        st.write(f"Risk of not paying: **{r['risk']:.1%}**. The bank says yes below {r['line']:.0%}.")
        st.dataframe(pd.DataFrame({"month": ui.MONTHS, "card used": [f"{u:.0%}" for u in person["used"]],
                                   "months late": person["late"]}), hide_index=True)
        log(vault, f"dashboard {who}")
