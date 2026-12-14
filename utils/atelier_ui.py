"""One shared view for the workshop, question drafts and full trainer rehearsals.

The browser receives public prompts plus the corrections for locked cases only.
Only the final learner submission uses the existing, idempotent attempt writer.
"""
from hashlib import sha256
import json
import re
from pathlib import Path
from secrets import token_hex

import streamlit as st
import streamlit.components.v1 as components

from utils import domain_player as player
from utils.atelier_feedback import feedback


WIDGET = Path(__file__).with_name("atelier_widget")
ATTEMPT = "_atelier_attempt"
REHEARSAL = "_atelier_rehearsal"
QUESTION = "_atelier_question"


# Original chapter titles describe the 40-case Domaine 1 sequence only.
_D1_CHAPTERS = (
    "Délimiter le traitement et les données utiles",
    "Choisir et justifier une base légale",
    "Contrôler les usages et les preuves",
    "Répondre aux personnes et vérifier les décisions",
)


def workshop_layout(quiz):
    """Use one public outline for navigation and reporting, regardless of record IDs."""
    questions = quiz["questions"]
    title = str(quiz.get("quiz_title") or "").strip()
    domains = {q["domain"].strip() for q in questions
               if isinstance(q.get("domain"), str) and q["domain"].strip()}
    question_domain = next(iter(domains)) if len(domains) == 1 else ""
    # A copied workshop may have a new quiz title but still retain the source
    # domain on its questions. Prefer explicit quiz-level metadata in that case.
    pattern = re.compile(r"\b(?:domaine|d)\s*0*(\d+)\b", re.IGNORECASE)
    domain, heading = "CDPO", title or question_domain or "CDPO"
    for label in (str(quiz.get("domain") or ""), title, question_domain):
        match = pattern.search(label)
        if not match:
            continue
        domain = f"Domaine {match[1]}"
        source = pattern.search(question_domain)
        if source and source[1] == match[1]:
            label, match = question_domain, source
        topic = label[match.end():].strip(" ·•—–-:|/")
        topic = re.split(r"\s*[—–·|]\s*atelier\b", topic, maxsplit=1, flags=re.IGNORECASE)[0]
        heading = "CDPO   /   " + domain + ("   •   " + topic if topic else "")
        break

    # No inferred subject labels for mixed sections or unfamiliar decks.
    n = len(questions)
    original = domain == "Domaine 1" and n == 40 and len(domains) <= 1
    chapters = []
    for start in range(0, n, 10):
        end = min(start + 10, n)
        caption = f"Cas {start + 1} à {end}" if end > start + 1 else f"Cas {end}"
        if original:
            caption = _D1_CHAPTERS[start // 10]
        chapters.append({"title": caption, "start": start, "end": end})
    return {"heading": heading, "domain": domain, "chapters": chapters}


def public_deck(questions, preview):
    shown = player.public_questions(questions)
    if preview:
        for q, view in zip(questions, shown):
            view.update(objective=q.get("learning_objective", ""),
                        source_id=q.get("source_bank_id", ""),
                        source_type=q.get("source_type", ""))
    return shown


def _validate_event(event, version, attempt_id):
    return (isinstance(event, dict) and event.get("version") == version
            and type(event.get("attempt_id")) is int and event["attempt_id"] == attempt_id
            and isinstance(event.get("request"), str) and 0 < len(event["request"]) <= 100)


def process(event, state, questions, shown, evaluator, *, version, attempt_id, full_preview=False):
    """Apply one action. Always grade the locked server copy, never client feedback."""
    if not _validate_event(event, version, attempt_id):
        raise ValueError("L’atelier a changé. Rouvre la version actuelle.")
    marks = state["marks"]
    action = event.get("action")
    if attempt_id == 0 and action == "close_preview":
        return True
    if attempt_id == 0 and action == "reset":
        marks.clear()
        return None
    if attempt_id > 0 and action == "finish":
        if len(marks) != len(questions):
            raise ValueError("Valide tous les cas avant d’enregistrer le bilan.")
        return {i + 1: player._decode(q, view, marks[str(i)]["answer"])
                for i, (q, view) in enumerate(zip(questions, shown))}
    i = event.get("index")
    if type(i) is not int or not 0 <= i < len(questions):
        raise ValueError("Sélectionne un cas de cet atelier.")
    # Only the trainer's saved rehearsal can request navigation to the
    # editor. The server supplies the question and never accepts a draft here.
    if action == "edit_question" and attempt_id == 0 and full_preview:
        return {"edit_index": i}
    if action != "mark":
        raise ValueError("Sélectionne un cas de cet atelier.")
    if str(i) in marks:
        # A retry cannot change an answer once its explanation has been shown.
        return None
    raw = event.get("answer")
    if not isinstance(raw, dict):
        raise ValueError("Vérifie ta réponse avant de la valider.")
    q, view = questions[i], shown[i]
    answer = {"unknown": raw.get("unknown"), "values": raw.get("values")}
    native = player._decode(q, view, answer)
    result = player.evaluate(q, native, evaluator)
    marks[str(i)] = {**feedback(q, view, native, result), "answer": answer}
    return None


def render(quiz, evaluator, *, attempt_id=0, learner_key=None, index=None):
    """A preview opens at an optional draft, in the same workshop layout."""
    preview = attempt_id == 0
    full_preview = preview and index is None
    key = (QUESTION if index is not None else REHEARSAL) if preview else ATTEMPT
    questions = quiz["questions"]
    shown = public_deck(questions, preview)
    layout = workshop_layout(quiz)
    version = player.question_version(shown)
    # A change to a marking key in an editor draft invalidates its old feedback,
    # even if no visible prompt changed. The private digest stays on the server.
    identity = (attempt_id, learner_key, index, version, layout,
                sha256(json.dumps(questions, ensure_ascii=False, sort_keys=True).encode()).digest() if preview else None)
    if st.session_state.get(key, {}).get("identity") != identity:
        st.session_state[key] = dict(identity=identity, marks={}, scope=token_hex(12), request="", error="")
    state = st.session_state[key]
    widget_key = "atelier_d1_" + state["scope"]
    event = state.get("pending") or st.session_state.get(widget_key)
    if event and isinstance(event, dict) and event.get("request") != state["request"]:
        try:
            result = process(event, state, questions, shown, evaluator, version=version, attempt_id=attempt_id,
                             full_preview=full_preview)
        except (ValueError, KeyError, TypeError, IndexError):
            state["error"] = "La réponse n’a pas été validée. Vérifie tes choix et réessaie."
        else:
            state["error"] = ""
            if result is not None:
                if preview:
                    st.session_state.pop(key, None)
                else:
                    # Keep the locked submission until SQL and report readback both succeed.
                    state["pending"] = event
                return result
        request = event.get("request")
        state["request"] = request if isinstance(request, str) and len(request) <= 100 else ""
    # Streamlit has a fixed toolbar. Leave room both on entry and when the
    # embedded view scrolls to the next case or its feedback.
    offset = "" if preview else ".stMain .block-container {padding-top: 4.25rem !important;}"
    st.html("<style>[data-testid='stMain'] {scroll-padding-top: 4.25rem;}" + offset + "</style>")
    component = components.declare_component("cdpo_atelier_d1", path=str(WIDGET))
    component(questions=shown, layout=layout, preview=preview, full_preview=full_preview,
              number=1 if index is None else index + 1, title=quiz.get("quiz_title", ""),
              marks=state["marks"], version=version, attempt_id=attempt_id, scope=state["scope"],
              request=state["request"], error=state["error"], key=widget_key, default=None)
    return None
