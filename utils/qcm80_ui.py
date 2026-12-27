"""One instance of the same Streamlit component for each preview or real draft."""
import hashlib
from pathlib import Path
import secrets
import time

import streamlit as st
import streamlit.components.v1 as components

from utils import question_ui
from utils import qcm80, quiz_progress as drafts

_component = components.declare_component("qcm80", path=str(Path(__file__).with_name("qcm80_widget")))


def _process(progress, owner, event):
    """The owner is authenticated by the application, not supplied by the iframe."""
    preview = owner is None
    if qcm80.due(progress):
        return "finish"
    if not isinstance(event, dict) or event.get("attempt") != progress["_scope"]:
        return
    receipt = progress.setdefault("_receipt", {})
    request = event.get("event_id")
    if not isinstance(request, str) or not 1 <= len(request) <= 64 or request == receipt.get("ack"):
        return
    action = event.get("action")
    if action == "back" and receipt.get("conflict"):
        return "leave"
    receipt.update(ack=request, error=None, conflict=False)
    try:
        if action == "expire":
            raise ValueError("Échéance non atteinte.")
        if preview:
            answers, position, exam = qcm80.next_state(progress, event)
            progress.update(entries=answers, position=position, exam=exam,
                            revision=progress["revision"]+1)
        else:
            qcm80.save(progress, owner, event)
        if action == "quit":
            return "leave"
        if action == "submit":
            return "finish"
    except drafts.Conflict:
        if qcm80.due(progress):
            return "finish"
        receipt.update(conflict=True, error="La copie a changé dans un autre onglet ou a déjà été remise. "
                       "Reviens au menu pour retrouver la dernière sauvegarde.")
    except ValueError:
        if action == "restore":
            receipt.update(error="Point de reprise indisponible. Ta copie n’a pas été remplacée.")
        else:
            receipt.update(error="La réponse ou le repère n’a pas été accepté. Vérifie ton choix et réessaie.")
    except Exception:
        receipt.update(error="Sauvegarde non confirmée. Garde cette page ouverte et réessaie.")


def render(progress, owner):
    scope = progress.setdefault("_scope", secrets.token_hex(16))
    key = "qcm80_" + scope
    event = st.session_state.get(key)
    result = _process(progress, owner, event)
    if result:
        return result
    if "_items" not in progress:
        progress["_items"] = qcm80.public_items(progress["quiz"])
    if owner is not None:
        # The site's fixed Streamlit toolbar must not obscure the countdown.
        st.html("<style>.stMain .block-container {padding-top:3.25rem !important}</style>")
    _component(qa19=question_ui.identity(progress["quiz"]), key=key, default=None, attempt=scope, preview=owner is None,
               title=progress["quiz"]["quiz_title"], questions=progress["_items"],
               answers=progress["entries"], flags=progress["exam"]["flags"],
               checkpoints=qcm80.points(progress),
               position=progress["position"], revision=progress["revision"],
               deadline=progress["exam"]["deadline"], server_now=time.time(),
               **progress.get("_receipt", {}))


def preview(quiz, *, start=0, full=False):
    key = "_qcm80_preview" if full else "_qcm80_sample"
    signature = hashlib.sha256(drafts._encode([start, quiz]).encode()).hexdigest()
    progress = st.session_state.get(key)
    if not progress or progress["signature"] != signature:
        progress = dict(quiz=quiz, signature=signature, entries={}, revision=0, position=start,
                        exam=dict(flags=[], sealed=False, deadline=time.time()+60*qcm80.minutes()))
        st.session_state[key] = progress
    outcome = render(progress, None)
    if outcome:
        st.session_state.pop(key, None)
        return True
    return False
