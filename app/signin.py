"""Sign-in for banks and customers, and the page each one gets. Hidden until the app is given a DATABASE_URL secret.

A bank adds a made-up customer and passes on an invite code. The customer uses it to make their own account, sees their own
dashboard, and decides if the bank may see it too. Who can open what is enforced in credit_risk.accounts.
"""
import time

import pandas as pd
import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

import panels
import ui
from credit_risk import connect
from credit_risk.accounts import INVITE_DAYS, KEEP_DAYS, MIN_PASSWORD, Accounts, Problem, SignedOut
from credit_risk.connect import PEOPLE
from credit_risk.vault import AccessDenied, TamperedData
from saving import address

IDLE = 30 * 60                              # seconds without a tap before the visitor is signed out


@st.cache_resource(show_spinner=False)
def _accounts(url: str) -> Accounts:
    return Accounts(url)


def accounts() -> Accounts:
    return _accounts(address())


def sign_out(note: str = "You are signed out."):
    st.session_state.pop("me", None)
    st.session_state["sign"] = dict(note=note)


def _been_away() -> bool:
    if "me" in st.session_state and time.time() - st.session_state.get("last_tap", 0) > IDLE:
        sign_out("You were away, so I signed you out.")
        return True
    return False


def me() -> dict | None:
    _been_away()
    who = st.session_state.get("me")
    st.session_state.last_tap = time.time()
    return who


def trying(action, *args):
    """Run one step. The visitor only reads plain words, and the log only gets the kind of error."""
    if _been_away():                        # a tap after a long pause does nothing
        return None
    s = st.session_state.setdefault("sign", {})
    s.pop("note", None)
    try:
        return action(*args)
    except Problem as p:
        s["note"] = str(p)
    except SignedOut:
        sign_out("This account was deleted.")
    except AccessDenied:
        s.update(note="That is closed. The customer has to say yes first.", open=None)
    except (SQLAlchemyError, TamperedData) as err:
        print("Sign-in problem:", type(err).__name__)
        s["note"] = "I can't reach the accounts right now. Try again soon."
    return None


def door():
    """The way in from the home page."""
    if address():
        who = me()
        st.button(f"🔐 Open my page ({who['name']})" if who else "🔐 Sign in: bank or customer", key="door_signin", width="stretch",
                  on_click=ui.go_to, args=("signin",))


def page(score):
    who = me() if address() else None
    s = st.session_state.setdefault("sign", {})
    with st.container(key="hud"):
        a, b, c = st.columns([1, 2.6, 2], vertical_alignment="center")
        a.button("🏠", key="home", help="Back to the start", on_click=ui.go_to, args=("home",))
        if who:
            b.markdown(f"{'🏦' if who['kind'] == 'bank' else '🙋'} **{who['name']}**")
            c.button("Sign out", key="sign_out", width="stretch", on_click=sign_out)
    st.session_state.guide = st.empty()
    st.session_state.help = ("A bank sees only its own customers, and only after they say yes. A customer sees only their own page. "
                             "Everyone here is made up, so please don't type real names or details.")
    if not address():
        ui.say("Sign-in is closed right now.", "think", "Tap 🏠")
    elif who is None:
        way_in(s)
    elif who["kind"] == "bank":
        bank_page(s, who, score)
    else:
        customer_page(s, who, score)
    if who and "me" in st.session_state:
        account_box(who)


# ---------- the two doors ----------
def way_in(s: dict):
    kind, new = s.get("kind"), s.get("new")
    note = s.get("note")

    def pick(**what):
        s.pop("note", None)
        s.update(what)

    if kind is None:
        ui.say(note or "Banks and customers have separate doors.", "hello", "Tap who you are")
        with ui.act(), st.container(key="tiles"):
            a, b = st.columns(2)
            a.button("🏦  \n**I'm a bank**", key="kind_bank", width="stretch", on_click=pick, kwargs=dict(kind="bank"))
            b.button("🙋  \n**I'm a customer**", key="kind_customer", width="stretch", on_click=pick, kwargs=dict(kind="customer"))
        return
    if new is None:
        ui.say("Is this your first time?" if kind == "bank" else "New here? You need a code from your bank.", "talk", "Tap one")
        with ui.act(), st.container(key="tiles"):
            a, b = st.columns(2)
            a.button("🌱  \n**I'm new**" if kind == "bank" else "🎟️  \n**I have a code**", key="new_yes", width="stretch", on_click=pick, kwargs=dict(new=True))
            b.button("🔑  \n**I have an account**", key="new_no", width="stretch", on_click=pick, kwargs=dict(new=False))
        st.button("◀ Back", key="back", type="tertiary", width="stretch", on_click=pick, kwargs=dict(kind=None))
        return

    def send():
        get = st.session_state.get
        name, password, code = get("sign_name", ""), get("sign_password", ""), get("sign_code", "")
        st.session_state["sign_password"] = ""                       # not kept after it was used
        db = trying(accounts)
        if db is None:
            return
        found = (trying(db.sign_in, kind, name, password) if not new else trying(db.new_bank, name, password) if kind == "bank" else
                 trying(db.new_customer, code, name, password))
        if found:
            st.session_state.me, st.session_state.last_tap = found, time.time()
            st.session_state["sign"] = dict(note="Your account is ready!" if new else f"Welcome back, {found['name']}!")
            st.session_state.new_page = True

    ui.say(note or ("Make up a name. Use a new password, not one you use elsewhere." if new else "Welcome back!"),
           "oops" if note else "hello", "Fill this in, then tap the button")
    with st.form("sign", border=True):
        if new and kind == "customer":
            st.text_input("🎟️ Code from your bank", key="sign_code", placeholder="ABCD-EFGH-JKLM-NPQR", autocomplete="off")
        st.text_input("🏦 Bank name" if kind == "bank" else "🙋 Your sign-in name", key="sign_name", max_chars=30, autocomplete="username")
        st.text_input(f"🔑 Password ({MIN_PASSWORD} letters or more)" if new else "🔑 Password", key="sign_password", type="password",
                      max_chars=200, autocomplete="new-password" if new else "current-password")
        with ui.act():
            st.form_submit_button("Make my account ▶" if new else "Sign in ▶", key="sign_send", type="primary", width="stretch", on_click=send)
    if new:
        ui.draw('<p class="center small">⚠️ Write the password down. Nobody can reset it.</p>')
    st.button("◀ Back", key="back", type="tertiary", width="stretch", on_click=pick, kwargs=dict(new=None))


# ---------- a bank's page ----------
def bank_page(s: dict, who: dict, score):
    note = s.get("note")
    people = trying(lambda: accounts().people(who))
    if people is None:
        ui.say(st.session_state["sign"].get("note", ""), "oops", "Tap 🏠, then try again")
        return
    s = st.session_state["sign"]
    chosen = next((p for p in people if p["id"] == s.get("open")), None)

    def show(file_id: str | None):
        s.pop("file", None)
        s.pop("note", None)
        s["open"] = file_id
        if next((p for p in people if p["id"] == file_id and p["state"] == "shared"), None):
            s["file"] = trying(lambda: accounts().bank_opens(who, file_id))        # one look, written down once

    def add(w: str):
        code = trying(lambda: accounts().add_person(who, w))
        if code:
            s["open"] = next((p["id"] for p in trying(lambda: accounts().people(who)) or [] if p["who"] == w), None)

    def remove(file_id: str):
        trying(lambda: accounts().remove_person(who, file_id))
        s.update(open=None, file=None)

    def adding(box, free):
        spots = [c for _ in range(0, len(free), 2) for c in box.columns(2)]
        for w, c in zip(free, spots):
            c.button(f"➕ {panels.badge(w)}", key=f"add_{w}", width="stretch", on_click=add, args=(w,))

    if chosen is None or chosen["state"] != "shared":
        s.pop("file", None)
    if chosen is None:
        free = [w for w in PEOPLE if w not in [p["who"] for p in people]]
        if not people:
            ui.say(note or "Your bank has no customers yet.", "cheer" if note else "hello", "Tap someone to add")
            ui.vault("locked")
            adding(ui.act(), free)
            return
        ui.say(note or "Only your bank can see this list.", "cheer" if note else "talk", "Tap a customer")
        sign = dict(waiting="🎟️ see code", private="🙈 not shared", shared="🔗 open")
        with ui.act(), st.container(key="tiles"):
            spots = [c for _ in range(0, len(people), 2) for c in st.columns(2)]
            for p, c in zip(people, spots):
                c.button(f"{PEOPLE[p['who']]['face']}  \n**{PEOPLE[p['who']]['name']}**  \n{sign[p['state']]}", key=f"file_{p['who']}", width="stretch",
                         on_click=show, args=(p["id"],))
        if free:
            with st.expander("➕ Add a customer"):
                adding(st.container(), free)
        return

    name, face = PEOPLE[chosen["who"]]["name"], PEOPLE[chosen["who"]]["face"]
    if chosen["state"] == "shared" and s.get("file"):
        person = s["file"]["person"]
        r = score(connect.to_row(person))
        panels.bank_view(person, r)
        panels.facts(person)
        ui.draw(f'<div class="step small">✅ {name} said yes. It ends on {s["file"]["until"]:%d %b %Y}.</div>')
        with st.expander("🔬 The numbers"):
            panels.numbers(person, r)
    elif chosen["state"] == "waiting":
        ui.say(f"{name}'s file is locked. Even you can't open it.", "talk", f"Give {name} this code")
        ui.joining((face, name), who["name"])
        st.code(chosen["code"], language=None)
        ui.draw(f'<p class="center small">{name} uses it to make an account. It works once, for {INVITE_DAYS} days.<br>'
                "Trying both sides? Copy it, sign out, then tap <b>I'm a customer</b>.</p>")
    elif chosen["state"] == "shared":
        ui.say(f"{name} just said yes!", "cheer", "Tap Open the dashboard")
        ui.joining((face, name), who["name"], joined=True)
        ui.act().button("📊 Open the dashboard ▶", key="open_file", type="primary", width="stretch", on_click=show, args=(chosen["id"],))
    else:
        ui.say(f"{name} has not said yes, so this stays locked.", "think", "Tap Back")
        ui.vault("locked")
    with (ui.act() if chosen["state"] == "private" else st.container()):
        st.button("◀ Back to my customers", key="back", type="secondary" if chosen["state"] == "private" else "tertiary", width="stretch",
                  on_click=show, args=(None,))
    with st.popover(f"🗑️ Remove {name}", type="tertiary"):
        st.write(f"This deletes {name}'s file for both of you. It can't be undone.")
        st.button("Yes, remove", key="remove", on_click=remove, args=(chosen["id"],))


# ---------- a customer's page ----------
def customer_page(s: dict, who: dict, score):
    note = s.get("note")
    found = trying(lambda: (accounts().my_file(who),))
    if found is None:
        ui.say(st.session_state["sign"].get("note", ""), "oops", "Tap 🏠, then try again")
        return
    s, file = st.session_state["sign"], found[0]

    def act(method: str, **then):
        if trying(lambda: (getattr(accounts(), method)(who),)):
            s.update(then)
            st.session_state.new_page = True                         # back to the top, where Penny is

    if file is None:
        def join():
            if trying(lambda: (accounts().join(who, st.session_state.get("join_code", "")),)):
                s["note"] = "You have a bank again!"
        ui.say(note or "Your bank removed your file.", "oops", "Type a new code from a bank")
        with st.form("join"):
            st.text_input("🎟️ Code from your bank", key="join_code", placeholder="ABCD-EFGH-JKLM-NPQR", autocomplete="off")
            with ui.act():
                st.form_submit_button("Join ▶", key="join_send", type="primary", width="stretch", on_click=join)
        return

    person, bank_name = file["person"], ui.html.escape(file["bank"])
    name = person["name"]
    if not file["shared"] and not s.get("said_no"):
        ui.say(f"You are {name}. Your phone buzzes!", "hello", "Tap No or Yes")
        panels.request(person["face"], bank_name)
        a, b = ui.act().columns(2)
        a.button("👎 No", key="say_no", width="stretch", on_click=s.update, kwargs=dict(said_no=True))
        b.button("👍 Yes, share", key="say_yes", type="primary", width="stretch", on_click=act, args=("say_yes",), kwargs=dict(boost=False))
        return
    r = score(connect.to_row(person))
    good, (move, gain) = r["score"] >= 650, r["best"]
    boosted, can_boost = s.get("boost") and gain >= 5, gain >= 5 and not s.get("boost")
    if can_boost:
        ui.say(f"Hi {name}! {'You are a yes.' if good else 'Not a yes yet.'}", "cheer" if good else "hello", "Tap the rocket")
    else:
        ui.say(f"+{gain} points!" if boosted else f"Great habits, {name}!", "cheer")
    ui.score_dial(r["score"] + (gain if boosted else 0))
    if can_boost:
        ui.act().button(f"🚀 Try this: {move}", key="boost", width="stretch", on_click=s.update, kwargs=dict(boost=True))
    elif boosted:
        panels.boosted(move, r["score"], gain)
    panels.facts(person)
    ui.joining((person["face"], name), file["bank"], joined=file["shared"])
    if file["shared"]:
        looks = sum(x["action"].startswith("bank") and x["allowed"] for x in file["looks"])
        ui.draw(f'<div class="step small">👀 {bank_name} looked {looks} time{"" if looks == 1 else "s"} · ends on {file["until"]:%d %b %Y}</div>')
        st.button("✋ Stop sharing", key="stop", width="stretch", on_click=act, args=("say_stop",), kwargs=dict(said_no=True))
    else:
        ui.draw(f'<div class="step small">🙈 {bank_name} can\'t see this.</div>')
        st.button("👍 Share with my bank", key="say_yes", width="stretch", on_click=act, args=("say_yes",))
    with st.expander("🔬 The numbers, and who looked"):
        panels.numbers(person, r)
        if file["looks"]:
            table = pd.DataFrame(file["looks"]).head(12)
            table["allowed"] = table["allowed"].map({True: "yes", False: "refused"})
            st.dataframe(table, hide_index=True)


# ---------- closing the account ----------
def account_box(who: dict):
    def close():
        password = st.session_state.get("close_password", "")
        st.session_state["close_password"] = ""
        if trying(lambda: (accounts().delete_account(who, password),)):
            sign_out("Your account is deleted.")

    files = "your customers' files" if who["kind"] == "bank" else "your file"
    with st.expander("⚙️ My account"), st.form("close", border=False):
        st.caption(f"Accounts nobody uses for {KEEP_DAYS} days are deleted. You are signed out when you reload the page. "
                   f"Deleting it also deletes {files}, and can't be undone.")
        st.text_input("🔑 Type your password to delete this account", key="close_password", type="password", max_chars=200, autocomplete="current-password")
        st.form_submit_button("🗑️ Delete my account", key="close_send", on_click=close)
