"""The save box at the foot of each panel. It is hidden until the app is given a DATABASE_URL secret."""
import base64
import hashlib
import json
import os
import tempfile
from pathlib import Path

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError
from streamlit.errors import StreamlitSecretNotFoundError

import panels
import ui
from credit_risk.connect import BANKS
from credit_risk.saves import KEEP_DAYS, ChangedElsewhere, NoSuchSave, Saves, SavesFull, tidy
from credit_risk.vault import TamperedData, VaultStore

LOADED = Path(__file__).stat().st_mtime_ns      # which version of this file is running; see streamlit_app.py


def address() -> str | None:
    try:
        return st.secrets.get("DATABASE_URL") or os.environ.get("DATABASE_URL")
    except StreamlitSecretNotFoundError:
        return os.environ.get("DATABASE_URL")


@st.cache_resource(show_spinner=False)
def _database(url: str) -> Saves:
    return Saves(url)


def database() -> Saves:
    return _database(address())


def visit() -> dict:
    """Everything needed to carry on later, besides the vault files. It is locked before it leaves the app."""
    s = panels.state()
    return dict(master=base64.b64encode(s["master"]).decode(), keys=s["keys"], links=s["links"], bank=s["bank"],
                stars=st.session_state.stars, visited=st.session_state.visited, step=s["step"])


def fingerprint() -> str:
    """Changes when there is something new to save."""
    root = Path(panels.state()["folder"].name)
    h = hashlib.sha256(json.dumps(visit(), sort_keys=True).encode())
    for f in sorted(root.rglob("*")):
        if f.is_file():
            h.update(f.relative_to(root).as_posix().encode() + f.read_bytes())
    return h.hexdigest()


def load(code: str):
    folder = tempfile.TemporaryDirectory(prefix="credit-quest-banks-")
    saved, version = database().read(code, Path(folder.name))
    master = base64.b64decode(saved["master"])
    store = VaultStore(Path(folder.name), master)
    st.session_state.panels = panels.fresh(folder, store, saved["keys"], master) | dict(
        links=saved["links"], bank=saved["bank"] if saved["bank"] in BANKS else "bank-a", step=saved.get("step", 3))
    st.session_state.stars = saved["stars"]
    st.session_state.visited = saved.get("visited", [])
    st.session_state.save = dict(code=tidy(code), version=version, seen=fingerprint())


def trying(action):
    """Run one database step. Nothing technical reaches the visitor, and the address never reaches the log."""
    try:
        action()
    except NoSuchSave:
        st.session_state.save_note = "That code doesn't open anything. Check each letter."
    except SavesFull:
        st.session_state.save_note = "There is no more room to save. You can keep playing."
    except ChangedElsewhere:
        try:
            load(st.session_state.save["code"])
            st.session_state.save_note = "Your other device saved something newer, so I opened that. Please do your last step again."
        except (NoSuchSave, SQLAlchemyError, TamperedData):
            st.session_state.pop("save", None)
            st.session_state.save_note = "This save was deleted on another device."
        return True
    except (SQLAlchemyError, TamperedData) as err:
        print("Saving problem:", type(err).__name__)
        st.session_state.save_note = "I can't reach the saved data right now. You can keep playing."
    return False


def keep_up():
    """After each step, send what changed. Runs at the end of the page."""
    save = st.session_state.get("save")
    if not save or not address():
        return
    now = fingerprint()
    if now == save["seen"]:
        return

    def send():
        save["version"] = database().write(save["code"], save["version"], Path(panels.state()["folder"].name), visit())
        save["seen"] = now
    if trying(send):
        st.rerun()


def box():
    if not address():
        return
    save = st.session_state.get("save")

    def start():
        def run():
            code, version = database().create(Path(panels.state()["folder"].name), visit())
            st.session_state.save = dict(code=code, version=version, seen=fingerprint())
        trying(run)

    def reopen():
        def run():
            load(st.session_state.get("typed_code", ""))
            st.session_state.save_note = "Welcome back! Everything is as you left it."
        trying(run)

    def forget():
        def run():
            database().delete(save["code"])
            st.session_state.pop("save", None)
            st.session_state.save_note = "Your saved data is deleted."
        trying(run)

    note = st.session_state.pop("save_note", None)
    with st.container(border=bool(save), key="savebox"):
        with st.empty():                              # always here, so the code box below keeps its place and stays open
            if note:
                ui.draw(ui.bubble(note, "cheer" if note.startswith("Welcome") else "think"))
        if save:
            ui.draw('<div class="step">💾 Saved. Your secret code:</div>')
            st.code(save["code"], language=None)
            ui.draw(f'<p class="center small">Write it down! It opens your banks on any device. Nobody can recover a lost code. '
                    f'Unused saves are deleted after {KEEP_DAYS} days.</p>')
            with st.popover("🗑️ Delete my saved data", type="tertiary"):
                st.write("This can't be undone.")
                st.button("Yes, delete it", key="save_delete", on_click=forget)
        else:
            with st.expander("💾 Save, or open a save"):
                st.button("💾 Save my banks and stars", key="save_start", width="stretch", on_click=start)
                with st.form("code", border=False):
                    st.text_input("🔑 I have a code", key="typed_code", placeholder="ABCD-EFGH-JKLM-NPQR", autocomplete="off")
                    st.form_submit_button("Open", key="save_open", width="stretch", on_click=reopen)
