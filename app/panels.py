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
from credit_risk.vault import AccessDenied, VaultStore, new_master_key


def state() -> dict:
    if "panels" not in st.session_state:
        folder = tempfile.TemporaryDirectory(prefix="credit-quest-banks-")     # removed when the session ends
        master = new_master_key()
        store, keys = connect.set_up(Path(folder.name), master)
        st.session_state.panels = fresh(folder, store, keys, master)
    s = st.session_state.panels
    if type(s["store"]) is not VaultStore:           # the app was updated in the middle of this visit
        blank = fresh(s["folder"], VaultStore(Path(s["folder"].name), s["master"]), s["keys"], s["master"])
        s = st.session_state.panels = blank | {k: v for k, v in s.items() if k not in ("store", "vaults")}
    return s


def fresh(folder, store, keys: dict[str, str], master: bytes) -> dict:
    return dict(folder=folder, store=store, keys=keys, master=master, vaults={}, bank="bank-a", tried=None, note=None,
                ask_bank=None, ask_who=None, links={}, open=None, viewer="customer", step=0, boost=False)


def vault_of(s: dict, bank: str):
    """Opened once in each visit, so the security log does not fill up with every tap."""
    if bank not in s["vaults"]:
        s["vaults"][bank] = s["store"].open(bank, s["keys"][bank])
    return s["vaults"][bank]


def badge(who: str) -> str:
    return f'{PEOPLE[who]["face"]} {PEOPLE[who]["name"]}'


# ---------- bank ----------
def bank():
    """Four small steps the first time, then everything stays open to play with."""
    s = state()
    ui.panel_top("bank", "Banks keep facts about people. Each bank has its own lock, so no bank can read another bank's files. "
                         "Everyone here is made up.")
    me = s["bank"]
    other = next(b for b in BANKS if b != me)
    vault = vault_of(s, me)
    people = connect.customers(vault)
    taken = {w for b in BANKS for w in connect.customers(vault_of(s, b))}
    free = [w for w in PEOPLE if w not in taken]
    step = s["step"] if people else 2                 # an empty bank starts by adding a customer
    if step == 2 and not free:
        step = 3
    if step == 3:
        ui.finished("bank")

    def pick(b: str):
        s.update(bank=b, tried=None, note=None)

    def unlock(with_key_of: str):
        """Really try to open this bank's vault with that bank's key."""
        try:
            s["store"].open(s["bank"], s["keys"][with_key_of])
            s.update(tried="mine", note=None, step=max(s["step"], 2))
        except AccessDenied:
            s.update(tried="other", note=None, step=max(s["step"], 1))

    def add(who: str):
        connect.save_customer(vault_of(s, s["bank"]), who)
        s.update(tried=None, step=3, note=f"{PEOPLE[who]['name']} is locked away!")

    def to_connect():
        s.update(ask_bank=me, ask_who=None, note=None)
        ui.go_to("connect")

    opened = s["tried"] == "mine"
    do = ["Tap the thief's key", f"Tap {BANKS[me]}'s key", "Tap someone to lock away", "Tap Connect"][step]
    if s["note"]:
        ui.say(s["note"], "cheer", do)
    elif not people:
        ui.say("This bank is empty.", "hello", do)
    elif opened:
        ui.say("The right key opens it!", "cheer", do)
    elif s["tried"] == "other":
        ui.say(f"Wrong key! {BANKS[me]} saw the thief.", "cheer", do)
    else:
        ui.say(f"{BANKS[me]}'s customer files are inside.", "talk", do)
    ui.dots(["🟣"] * step, 3)
    ui.vault("open" if opened else "alarm" if s["tried"] == "other" else "locked")
    if people:
        ui.draw('<div class="files">' + "".join(
            f'<div class="card good"><div class="face">{PEOPLE[w]["face"]}</div><b>{PEOPLE[w]["name"]}</b></div>' if opened else
            f'<div class="card {"bad" if s["tried"] == "other" else ""}"><div class="face">🔒</div>'
            f'<div class="small code">{vault.path(w).read_bytes()[12:17].hex(" ")}</div></div>' for w in people) + "</div>")

    def keys(columns):
        for c, key, label, with_key_of, used in ((columns[0], "key_other", f"🥷 {BANKS[other]}'s key", other, s["tried"] == "other"),
                                                 (columns[1], "key_mine", f"🗝️ {BANKS[me]}'s key", me, opened)):
            c.button(label, key=key, width="stretch", disabled=used, on_click=unlock, args=(with_key_of,))

    def adding(box):
        for w, c in zip(free, box.columns(2)):
            c.button(f"➕ {badge(w)}", key=f"add_{w}", width="stretch", on_click=add, args=(w,))

    if step == 0:
        ui.act().button(f"🥷 Thief: use {BANKS[other]}'s key", key="key_other", width="stretch", on_click=unlock, args=(other,))
    elif step == 1:
        ui.act().button(f"🗝️ Use {BANKS[me]}'s key", key="key_mine", width="stretch", on_click=unlock, args=(me,))
    elif step == 2:
        adding(ui.act())
    else:
        ui.act().button("🔗 Connect a customer ▶", key="to_connect", type="primary", width="stretch", on_click=to_connect)
        with st.expander("🧰 Play with the vault"):
            keys(st.columns(2))
            if free:
                adding(st.container())
    with st.expander("🏦 Visit another bank"):
        for b, c in zip(BANKS, st.columns(len(BANKS))):
            c.button(BANKS[b], key=f"bank_{b}", width="stretch", type="primary" if b == me else "secondary", on_click=pick, args=(b,))
    with st.expander("🔬 Security log"):
        st.write("The seal is unbroken." if vault.audit.is_intact() else "⚠️ This log has been edited.")
        log(vault)
        st.caption("Each file is locked with AES-256-GCM and a key only this bank has. How it works: SECURITY.md in the repo.")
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

    def tiles(options):
        """Big buttons, two or three in a row."""
        with ui.act(), st.container(key="tiles"):
            wide = 3 if len(options) == 3 else 2
            for i in range(0, len(options), wide):
                for (key, label, off, action, args), c in zip(options[i:i + wide], st.columns(wide)):
                    c.button(label, key=key, width="stretch", disabled=off, on_click=action, args=args)

    if s["ask_bank"] is None:
        ui.say("Join a customer to their bank.", "hello", "Tap a bank")
        ui.joining(None, None)
        count = {b: len(connect.customers(vault_of(s, b))) for b in BANKS}
        tiles([(f"ask_{b}", f"🏦  \n{BANKS[b]}  \n{'👤' * count[b] or 'empty'}", not count[b],
                lambda b=b: s.update(ask_bank=b, said_no=False), ()) for b in BANKS])
        return
    bank_name = BANKS[s["ask_bank"]]
    vault = vault_of(s, s["ask_bank"])
    if s["ask_who"] is None:
        ui.say(f"These are {bank_name}'s customers.", "talk", "Tap a customer")
        ui.joining(None, bank_name)
        tiles([(f"who_{w}", f"{PEOPLE[w]['face']}  \n{PEOPLE[w]['name']}{'  \n🔗 connected' if w in s['links'] else ''}", False,
                see if w in s["links"] else lambda s, w: s.update(ask_who=w, said_no=False), (s, w)) for w in connect.customers(vault)])
        st.button("◀ Another bank", key="back", type="tertiary", width="stretch", on_click=go_back)
        return
    who = s["ask_who"]
    name = PEOPLE[who]["name"]
    if who in s["links"]:
        ui.finished("connect")
        ui.say("Connected!", "cheer", "Tap Open the dashboard")
        ui.joining((PEOPLE[who]["face"], name), bank_name, joined=True)
        ui.act().button("📊 Open the dashboard ▶", key="see", type="primary", width="stretch", on_click=see, args=(s, who))
        return

    def yes():
        s["links"][who] = dict(bank=s["ask_bank"], key=connect.say_yes(vault, who))

    ui.say("That's fine! No yes, no dashboard." if s.get("said_no") else f"Now you are {name}. Your phone buzzes!", "think", "Tap No or Yes")
    request(PEOPLE[who]["face"], bank_name)
    a, b = ui.act().columns(2)
    a.button("👎 No", key="say_no", width="stretch", on_click=s.update, kwargs=dict(said_no=True))
    b.button("👍 Yes, connect", key="say_yes", type="primary", width="stretch", on_click=yes)
    st.button("◀ Another customer", key="back", type="tertiary", width="stretch", on_click=go_back)


def request(face: str, bank_name: str):
    """The question on the customer's phone."""
    uses = "".join(f"<span><b>{e}</b>{t}</span>" for e, t in connect.USES)
    ui.draw(f'<div class="phone"><div class="face">{face}</div><b>{bank_name} wants to see:</b><div class="uses">{uses}</div>'
            f'<div class="small">⏳ {connect.DAYS} days · ✋ stop any time</div></div>')


def see(s: dict, who: str):
    s.update(open=who, ask_who=None, viewer="customer", boost=False)
    ui.go_to("dashboard")


# ---------- dashboard ----------
def bank_view(person: dict, r: dict):
    """What the bank reads first: how risky this customer is, and what to do."""
    good, name = r["score"] >= 650, person["name"]
    ui.say(f"{name} is doing well." if good and not any(person["late"]) else f"{name} is a yes. Keep an eye on them." if good else
           f"{name} may need help. Call kindly, before the next bill!", "cheer" if good else "think")
    ui.risk_road(r["risk"], r["line"])
    ui.verdict(good, "safe to lend" if good else "help first")


def boosted(move: str, score: int, gain: int):
    ui.draw(f'<div class="word">🚀 If you do this: <b>{html.escape(move)}</b> · {score} ➜ <b>{score + gain}</b></div>')


def facts(person: dict):
    on_time = sum(not n for n in person["late"])
    ui.rings([(f'{on_time}/6', "months on time", on_time / 6, on_time == 6),
              (f'{person["used"][-1]:.0%}', "of card used", person["used"][-1], person["used"][-1] <= .5),
              (f'{person["paid"]:.0%}', "of bill paid", person["paid"], person["paid"] >= .5)])
    ui.six_months(person["used"], person["late"])


def numbers(person: dict, r: dict):
    ui.pushes(r["pushes"])
    st.write(f"Risk of not paying: **{r['risk']:.1%}**. The bank says yes below {r['line']:.0%}.")
    st.dataframe(pd.DataFrame({"month": ui.MONTHS, "card used": [f"{u:.0%}" for u in person["used"]],
                               "months late": person["late"]}), hide_index=True)


def dashboard(score):
    """`score` turns a customer's row into their score, risk, reasons, best move and the bank's line."""
    s = state()
    ui.panel_top("dashboard", "The customer and their bank look at the same facts. The score is a toy score, not CIBIL. 650 or more is a yes.")
    links = s["links"]
    if not links:
        ui.say("Nobody is connected yet.", "think", "Tap Connect")
        ui.joining(None, None)
        ui.act().button("🔗 Connect a customer ▶", key="to_connect", type="primary", width="stretch", on_click=ui.go_to, args=("connect",))
        return
    who = s["open"] if s["open"] in links else next(iter(links))
    if len(links) > 1:
        for w, c in zip(links, st.columns(len(links))):
            c.button(badge(w), key=f"open_{w}", width="stretch", type="primary" if w == who else "secondary",
                     on_click=s.update, kwargs=dict(open=w, boost=False))
    link = links[who]
    bank_name, vault = BANKS[link["bank"]], vault_of(s, link["bank"])
    as_bank = s["viewer"] == "bank"
    tabs = st.container()
    try:
        file = connect.open_dashboard(vault, who, None if as_bank else link["key"])
    except AccessDenied:                              # the yes has ended
        ui.say("This yes has ended, so the dashboard is closed. Connect again to open it.", "oops")
        links.pop(who)
        return
    person, r = file["person"], score(connect.to_row(file["person"]))
    good, name = r["score"] >= 650, person["name"]
    move, gain = r["best"]
    did_boost = s["boost"] and not as_bank and gain >= 5
    can_boost = gain >= 5 and not as_bank and not did_boost

    def side(box, key: str, label: str, viewer: str):
        box.button(label, key=key, width="stretch", type="primary" if s["viewer"] == viewer else "secondary",
                   on_click=s.update, kwargs=dict(viewer=viewer, boost=False))
    a, b = tabs.columns(2)
    side(a, "as_customer", f"{badge(who)} sees", "customer")
    with b, (st.container() if as_bank or can_boost else ui.act()):
        side(st, "as_bank", f"🏦 {bank_name} sees", "bank")

    if as_bank:
        ui.finished("dashboard")
        bank_view(person, r)
    else:
        if did_boost:
            ui.say(f"+{gain} points!", "cheer", f"Tap {bank_name} sees")
        elif can_boost:
            ui.say(f"Hi {name}! {'You are a yes.' if good else 'Not a yes yet.'}", "cheer" if good else "hello", "Tap the rocket")
        else:
            ui.say(f"Great habits, {name}!", "cheer", f"Tap {bank_name} sees")
        ui.score_dial(r["score"] + (gain if did_boost else 0))
        if can_boost:
            ui.act().button(f"🚀 Try this: {move}", key="boost", width="stretch", on_click=s.update, kwargs=dict(boost=True))
        elif did_boost:
            boosted(move, r["score"], gain)
    facts(person)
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
        numbers(person, r)
        log(vault, f"dashboard {who}")
