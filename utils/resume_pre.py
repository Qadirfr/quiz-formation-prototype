"""Resumable CDPO pre-assessment; the legacy/preview widget remains opt-in free."""

from secrets import token_hex

import streamlit as st
import streamlit.components.v1 as components

from utils import question_ui
from utils import cdpo_preassessment as cdpo
from utils.quiz_progress import Conflict


def _answer(question, answer):
    """Allow a partially answered row set, never labels, grades or extra fields."""
    if answer is None:
        return None
    if not isinstance(answer, dict) or set(answer) != {"unknown", "values"}:
        raise ValueError
    unknown, values = answer["unknown"], answer["values"]
    if type(unknown) is not bool or not isinstance(values, list):
        raise ValueError
    if len(values) > len(question["key"]) or (unknown and values):
        raise ValueError
    for value in values:
        if value is None and question["mode"] in ("fill", "sort", "match"):
            continue
        if type(value) is not int or not 0 <= value < len(question["options"]):
            raise ValueError
    if question["mode"] in ("multiple", "image", "order") and len(set(values)) != len(values):
        raise ValueError
    if not unknown and not any(value is not None for value in values):
        return None
    return {"unknown": unknown, "values": values}


def _grade(progress):
    items = progress["quiz"]["questions"]
    answers = [progress["entries"].get(str(i)) for i in range(len(items))]
    return cdpo.grade(answers, items)


def _process(progress, learner_id, event):
    """Checkpoint only the dirty answers. Only 'finish' requests a marked paper."""
    from utils import resume_ui

    items = progress["quiz"]["questions"]
    action = event.get("action")
    prepared = progress["activity"].startswith("quiz:") and progress["quiz"].get("_pre_reader")
    if ((progress["activity"] != "pre" and not prepared) or action not in ("save", "leave", "finish")
            or type(event.get("attempt_id")) is not int or event["attempt_id"] != progress["attempt_id"]
            or event.get("scope") != progress["_pre"]["scope"]):
        raise ValueError
    if type(event.get("revision")) is not int or event["revision"] != progress["revision"]:
        raise Conflict()
    position = event.get("position")
    if type(position) is not int or not 0 <= position < len(items):
        raise ValueError
    changes = event.get("changes")
    slots = {str(i): q for i, q in enumerate(items)}
    if not isinstance(changes, dict) or not changes.keys() <= slots.keys():
        raise ValueError
    patch = {key: _answer(slots[key], answer) for key, answer in changes.items()}
    if patch or position != progress["position"]:
        resume_ui.checkpoint(progress, learner_id, patch, position)
    if action == "finish":
        return _grade(progress)
    if action == "leave":
        resume_ui.leave()
    return None


def render(progress, learner_id):
    """Process each component event once, before rendering its acknowledgement."""
    if "_pre" not in progress:
        progress["_pre"] = {"scope": token_hex(16), "request": ""}
    runtime = progress["_pre"]
    if runtime.get("finish"):
        # A failed final SQL submission can be retried without losing the request.
        return _grade(progress)
    key = "cdpo_resume_" + runtime["scope"]
    event = st.session_state.get(key)
    request = event.get("request") if isinstance(event, dict) else None
    if isinstance(request, str) and 0 < len(request) <= 100 and request != runtime["request"]:
        if (runtime.get("conflict") and event.get("action") == "reopen"
                and event.get("scope") == runtime["scope"] and event.get("attempt_id") == progress["attempt_id"]):
            from utils import resume_ui
            resume_ui.leave()
            return None
        runtime.update(request=request, error="", conflict=False)
        try:
            marked = _process(progress, learner_id, event)
        except Conflict:
            runtime.update(error="La copie a changé dans une autre session. Reviens au menu pour la rouvrir.",
                           conflict=True)
        except ValueError:
            runtime["error"] = "La sélection n’a pas pu être validée. Vérifie tes réponses."
        except Exception:
            runtime["error"] = "Sauvegarde non confirmée. Garde cet onglet ouvert et réessaie."
        else:
            if marked is not None:
                runtime["finish"] = True
                return marked
    widget = components.declare_component("cdpo_resume", path=str(cdpo.WIDGET))
    widget(qa19=question_ui.pilot(len(progress["quiz"]["questions"])),
           questions=cdpo.public_questions(progress["quiz"]["questions"]),
           attempt_id=progress["attempt_id"], key=key, default=None,
           resume={**runtime, "revision": progress["revision"], "entries": progress["entries"],
                   "position": progress["position"]})
    return None
